"""Blocking Grokbot playback client; run ``python -m diin.device --help``."""

import argparse
import http.client
import json
import os
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlsplit


MAX_WAV_BYTES = 16 * 1024 * 1024
DEFAULT_SERVICE_URL = "http://127.0.0.1:8766"


class DeviceError(Exception):
    """The device could not request or play the reply."""


@dataclass(frozen=True)
class PlaybackResult:
    turn_id: str
    status: str  # "played" or "duplicate"
    launch_delay_ms: float | None = None


def _validate_wav(wav: bytes) -> None:
    """Check all declared RIFF chunk boundaries, not just the audio header."""
    if (len(wav) < 12 or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE"
            or int.from_bytes(wav[4:8], "little") != len(wav) - 8):
        raise DeviceError("Expected one complete RIFF/WAVE file")
    offset = 12
    fmt = audio = False
    while offset < len(wav):
        if offset + 8 > len(wav):
            raise DeviceError("Incomplete WAV chunk header")
        kind, size = struct.unpack_from("<4sI", wav, offset)
        start = offset + 8
        offset = start + size + size % 2  # RIFF chunks are word-aligned
        if offset > len(wav):
            raise DeviceError("Incomplete WAV chunk")
        if kind == b"fmt ":
            if (fmt or size < 16 or struct.unpack_from("<HHIIHH", wav, start)
                    != (1, 1, 24000, 48000, 2, 16)):
                raise DeviceError("Expected 24 kHz mono PCM16 WAV")
            fmt = True
        elif kind == b"data":
            if not fmt or audio or not size or size % 2:
                raise DeviceError("Invalid PCM sample data")
            audio = True
    if not audio:
        raise DeviceError("No PCM sample data")


def _launch_player(path: Path):
    if sys.platform == "darwin":
        args = ["afplay", str(path)]
    elif sys.platform == "win32":
        # Pass the path as data, never as PowerShell source.
        return subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; "
             "(New-Object System.Media.SoundPlayer $env:GROKBOT_WAV_PATH).PlaySync()"],
            env={**os.environ, "GROKBOT_WAV_PATH": str(path)}, stdin=subprocess.DEVNULL,
        )
    else:
        args = ["aplay", "-q", str(path)]
    return subprocess.Popen(args, stdin=subprocess.DEVNULL)


class GrokbotClient:
    """Reuse one client per speaker. Each speak call blocks until playback exits."""

    def __init__(self, service_url=None, *, state_path=None, timeout=120, launch_player=None):
        base = service_url or os.getenv("GROKBOT_SERVICE_URL") or DEFAULT_SERVICE_URL
        self.url = urlsplit(base)
        if (self.url.scheme not in ("http", "https") or not self.url.hostname
                or self.url.username is not None or self.url.query or self.url.fragment):
            raise DeviceError("Expected an HTTP(S) service URL without credentials, query or fragment")
        prefix = self.url.path.rstrip("/")
        self.endpoint = prefix if prefix.endswith("/speak") else prefix + "/speak"
        self.token = os.getenv("GROKBOT_TOKEN")
        self.timeout = timeout
        self.launch_player = launch_player or _launch_player
        self.speaker_lock = threading.Lock()
        state_home = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local" / "state")
        self.state_path = Path(state_path or os.getenv("GROKBOT_STATE_PATH")
                               or state_home / "grokbot" / "turns.sqlite3").expanduser()
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.state_path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS turns (id TEXT PRIMARY KEY NOT NULL)")

    def _fetch(self, text: str, mode: str) -> bytes:
        transport = (http.client.HTTPSConnection if self.url.scheme == "https"
                     else http.client.HTTPConnection)
        headers = {"Accept": "audio/wav", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        body = json.dumps({"text": text, "mode": mode}).encode("utf-8")
        try:
            # Connect only to the configured host; never follow credentialed redirects.
            with closing(transport(self.url.hostname, self.url.port, timeout=self.timeout)) as conn:
                conn.request("POST", self.endpoint, body, headers)
                with conn.getresponse() as response:
                    if response.status != 200 or response.getheader("Content-Range") is not None:
                        raise DeviceError(f"Expected full audio response (HTTP {response.status})")
                    if response.headers.get_content_type() != "audio/wav":
                        raise DeviceError("Speech service did not return audio/wav")
                    length = response.getheader("Content-Length")
                    if length is not None and (not length.isascii() or not length.isdecimal()
                                               or len(length) > 10 or int(length) > MAX_WAV_BYTES):
                        raise DeviceError("Invalid or oversized audio Content-Length")
                    wav = response.read(MAX_WAV_BYTES + 1)
                    if len(wav) > MAX_WAV_BYTES or (length is not None and int(length) != len(wav)):
                        raise DeviceError("Incomplete or oversized audio response")
        except (OSError, http.client.HTTPException) as exc:
            raise DeviceError(f"Speech request failed: {exc}") from exc
        _validate_wav(wav)
        return wav

    def speak(self, text: str, *, turn_id: str, mode: str = "diin") -> PlaybackResult:
        started = time.monotonic()
        if not all(isinstance(s, str) and s.strip() for s in (text, turn_id)):
            raise DeviceError("text and turn_id must be nonempty strings")
        if mode not in ("diin", "default"):
            raise DeviceError("Mode must be 'diin' or 'default'")
        # Commit before the POST. A second thread/process (or a reboot) sees the
        # reservation; no DB transaction is held over network or player I/O.
        with closing(sqlite3.connect(self.state_path)) as db, db:
            claimed = db.execute("INSERT OR IGNORE INTO turns VALUES (?)", (turn_id,)).rowcount
        if not claimed:
            return PlaybackResult(turn_id, "duplicate")
        launch_attempted = False
        try:
            with self.speaker_lock, tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "reply.wav"
                path.write_bytes(self._fetch(text, mode))
                launch_attempted = True
                try:
                    player = self.launch_player(path)
                except OSError as exc:
                    raise DeviceError(f"Could not launch audio player: {exc}") from exc
                delay = (time.monotonic() - started) * 1000
                status = player.wait()
                if status:
                    raise DeviceError(f"Audio player exited with status {status}")
                return PlaybackResult(turn_id, "played", round(delay, 1))
        finally:
            if not launch_attempted:
                with closing(sqlite3.connect(self.state_path)) as db, db:
                    db.execute("DELETE FROM turns WHERE id = ?", (turn_id,))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Speak one completed robot reply")
    parser.add_argument("text", nargs="?", help="Reply text (default or '-': read through stdin EOF)")
    parser.add_argument("--turn-id", help="Stable completed-turn ID (default: a new UUID)")
    parser.add_argument("--mode", default="diin", choices=("diin", "default"), help="Relay mode (default: diin)")
    parser.add_argument("--service-url", help="Private relay base URL (default: GROKBOT_SERVICE_URL)")
    parser.add_argument("--state-path", help="Local SQLite ledger path (default: GROKBOT_STATE_PATH)")
    args = parser.parse_args(argv)
    text = sys.stdin.read() if args.text in (None, "-") else args.text
    try:
        client = GrokbotClient(args.service_url, state_path=args.state_path)
        result = client.speak(text, turn_id=args.turn_id if args.turn_id is not None else str(uuid.uuid4()),
                              mode=args.mode)
    except (DeviceError, OSError, sqlite3.Error, ValueError) as exc:
        print(f"grokbot: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(asdict(result)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
