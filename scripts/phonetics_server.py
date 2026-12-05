#!/usr/bin/env python3
"""Diin phonetics test. Plays the saved Filipino clips for the eight lines.

Does not load SpeechT5. A spelling that is not already saved is sent to
Boses (halohalo/tts-fil, FIL_0078) when SAPIN_API_KEY is set on the server.
"""

from __future__ import annotations

import base64
import json
import socket
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from diin.lines import read_lines, update_line
from diin.listening.log import append_listener_pick
from diin.pcm import SAMPLE_RATE, pcm_frames
from diin.voice.boses import BosesClient, BosesError

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "listener"
LINES_CSV = ROOT / "data" / "lines.csv"
RESULTS_CSV = ROOT / "data" / "listener_results.csv"
CLIPS = ROOT / "samples" / "phonetics"
DEFAULT_PORT = 8765
SLOTS = (
    ("default", "plain"),
    ("a", "respell_a"),
    ("b", "respell_b"),
    ("c", "respell_c"),
)


def _lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return None


def clip_index() -> dict[str, Path]:
    found: dict[str, Path] = {}
    if not LINES_CSV.is_file():
        return found
    for row in read_lines(LINES_CSV):
        line_id = row["id"].strip()
        for slot, column in SLOTS:
            text = (row.get(column) or "").strip()
            path = CLIPS / f"{line_id}__{slot}.wav"
            if text and path.is_file():
                found[text] = path
    return found


def wav_payload(data: bytes, source: str) -> dict:
    frames = pcm_frames(data)
    seconds = len(frames) / 2 / SAMPLE_RATE
    return {
        "sample_rate": SAMPLE_RATE,
        "stats": f"{seconds:.2f}s, Filipino FIL_0078, {source}",
        "settings": json.dumps(
            {
                "backend": "local",
                "model": "halohalo/tts-fil",
                "voice": "FIL_0078",
                "source": source,
            },
            sort_keys=True,
        ),
        "audio_base64": base64.b64encode(data).decode("ascii"),
    }


app = FastAPI(title="Diin phonetics test")
app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


class SynthesizeBody(BaseModel):
    text: str = Field(min_length=1, max_length=4096)
    speaker: str | None = None
    backend: str = "local"
    hosted_voice: str | None = None


class RespellingsBody(BaseModel):
    respell_a: str = ""
    respell_b: str = ""
    respell_c: str = ""


class PickBody(BaseModel):
    tester: str
    line_id: str
    pick: str
    chosen_text: str = ""
    note: str = ""
    backend: str = "local"
    hosted_voice: str = ""
    voice_settings: str = ""
    candidate_labels: str = ""


@app.get("/")
def index_page():
    return FileResponse(WEB / "index.html")


@app.get("/api/meta")
def api_meta():
    return {
        "backends": ["local"],
        "default_backend": "local",
        "speakers": ["FIL_0078"],
        "active_speaker": "FIL_0078",
        "hosted_voices": [],
        "hosted_voice": "",
        "hosted_available": False,
        "show_speaker": False,
        "voice_note": "Leave Backend on local. These clips are the Filipino voice FIL_0078.",
    }


@app.get("/api/lines")
def api_lines():
    return {"lines": read_lines(LINES_CSV)}


@app.post("/api/synthesize")
def api_synthesize(body: SynthesizeBody):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Type a line first.")
    path = clip_index().get(text)
    if path is not None:
        try:
            return wav_payload(path.read_bytes(), "saved clip")
        except ValueError as exc:
            raise HTTPException(status_code=500, detail="Saved clip is not a valid WAV.") from exc
    try:
        wav = BosesClient().speak(text)
    except BosesError as exc:
        raise HTTPException(
            status_code=503,
            detail="That spelling has no saved clip. Set SAPIN_API_KEY on the server and play again.",
        ) from exc
    return wav_payload(wav, "live")


@app.post("/api/lines/{line_id}/respellings")
def api_save_respellings(line_id: str, body: RespellingsBody):
    try:
        update_line(
            LINES_CSV,
            line_id,
            respell_a=body.respell_a,
            respell_b=body.respell_b,
            respell_c=body.respell_c,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=f"Unknown line {line_id}") from err
    return {"ok": True, "line_id": line_id}


@app.post("/api/picks")
def api_log_pick(body: PickBody):
    if not body.tester.strip():
        raise HTTPException(status_code=400, detail="Enter your name first.")
    append_listener_pick(
        RESULTS_CSV,
        tester=body.tester,
        line_id=body.line_id,
        pick=body.pick,
        chosen_text=body.chosen_text,
        note=body.note,
        backend=body.backend,
        hosted_voice=body.hosted_voice,
        voice_settings=body.voice_settings,
        candidate_labels=body.candidate_labels,
    )
    try:
        shown = str(RESULTS_CSV.relative_to(ROOT))
    except ValueError:
        shown = str(RESULTS_CSV)
    return {"ok": True, "path": shown}


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (0.0.0.0 for same Wi-Fi)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    lan = _lan_ip()
    print("Diin phonetics test")
    print(f"  On this laptop:  http://127.0.0.1:{args.port}/")
    if lan:
        print(f"  Same Wi-Fi:      http://{lan}:{args.port}/")
    print("  Backend stays on local. Clips are Filipino FIL_0078.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
