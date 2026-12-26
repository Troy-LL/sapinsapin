import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

from diin.device import DeviceError, GrokbotClient


def pcm_wav(*, channels=1, rate=24000, width=2, frames=240):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((channels, width, rate, frames, "NONE", "not compressed"))
        w.writeframes(bytes(channels * width * frames))
    return buf.getvalue()


class Relay(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.requests.append((self.path, self.headers, json.loads(body)))
        self.server.entered.set()
        self.server.release.wait(timeout=5)
        status, headers, wav = self.server.reply
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(wav)

    def log_message(self, *_):
        pass


class DeviceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state" / "turns.sqlite3"
        self.wav = pcm_wav()
        self.relay = ThreadingHTTPServer(("127.0.0.1", 0), Relay)
        self.relay.requests = []
        self.relay.entered = threading.Event()
        self.relay.release = threading.Event()
        self.relay.release.set()
        self.good = (200, {"Content-Type": "audio/wav", "Content-Length": str(len(self.wav))}, self.wav)
        self.relay.reply = self.good
        self.url = f"http://127.0.0.1:{self.relay.server_port}"
        server = threading.Thread(target=self.relay.serve_forever, kwargs={"poll_interval": 0.01})
        server.start()
        self.addCleanup(self.relay.server_close)
        self.addCleanup(server.join)
        self.addCleanup(self.relay.shutdown)
        self.addCleanup(self.relay.release.set)
        self.player = Mock()
        self.player.return_value.wait.return_value = 0

    def client(self):
        return GrokbotClient(self.url, state_path=self.state, launch_player=self.player)

    def test_device_requires_https_beyond_loopback(self):
        with patch.dict(os.environ, {"GROKBOT_TOKEN": "fixture"}):
            with self.assertRaisesRegex(DeviceError, "HTTPS"):
                GrokbotClient("http://relay.invalid", state_path=self.state)
            GrokbotClient("https://relay.invalid", state_path=self.state)

    def test_complete_wave_request_auth_and_launch_timing(self):
        clock = Mock()
        clock.monotonic.return_value = 10.0
        handle = Mock()

        def launch(path):
            self.assertEqual(path.read_bytes(), self.wav)
            clock.monotonic.return_value += 0.125

            def wait():
                self.assertTrue(path.exists())
                clock.monotonic.return_value += 5
                return 0

            handle.wait.side_effect = wait
            return handle

        with patch.dict(os.environ, {"GROKBOT_TOKEN": "relay-only", "SAPIN_API_KEY": "not-for-robot"}):
            client = self.client()
        self.player.side_effect = launch
        with patch("diin.device.time", clock):
            result = client.speak("Kumustá po!", turn_id="conversation:10")
        self.assertEqual((result.status, result.launch_delay_ms), ("played", 125))
        self.assertFalse(self.player.call_args.args[0].exists())
        self.assertEqual(len(self.relay.requests), 1)
        path, headers, data = self.relay.requests[0]
        self.assertEqual(path, "/speak")
        self.assertEqual(data, {"text": "Kumustá po!", "mode": "diin"})
        self.assertEqual(headers["Authorization"], "Bearer relay-only")
        self.assertNotIn("not-for-robot", str(headers))
        self.assertEqual(headers["Accept"], "audio/wav")

    def test_same_id_while_in_flight_and_after_reconnect(self):
        client = self.client()
        self.relay.release.clear()
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(client.speak, "Unang sagot", turn_id="same")
            try:
                self.assertTrue(self.relay.entered.wait(timeout=2))
                for duplicate in [client, self.client()]:
                    result = duplicate.speak("redelivery", turn_id="same")
                    self.assertEqual((result.status, result.launch_delay_ms), ("duplicate", None))
            finally:
                self.relay.release.set()
            self.assertEqual(first.result(timeout=3).status, "played")
        self.assertEqual(self.client().speak("redelivery", turn_id="same").status, "duplicate")
        self.assertEqual(len(self.relay.requests), 1)
        self.player.assert_called_once()

    def test_bad_responses_never_launch_and_can_retry(self):
        wav = self.wav
        headers = {"Content-Type": "audio/wav"}
        # A valid RIFF envelope can still contain an incomplete data chunk.
        bad_chunk = wav[:40] + struct.pack("<I", len(wav) * 2) + wav[44:]
        cases = [
            (503, headers, b"temporarily unavailable"),
            (302, {**headers, "Location": self.url + "/other"}, b""),
            (206, headers, wav),
            (200, {**headers, "Content-Range": "bytes 0-3/10"}, wav),
            (200, {"Content-Type": "application/json"}, b'{"ok": false}'),
            (200, {**headers, "Content-Length": str(len(wav) + 10)}, wav),
            (200, {**headers, "Content-Length": "999999999"}, b""),
            (200, headers, wav[:-2]),
            (200, headers, bad_chunk),
            (200, headers, wav + wav),
            (200, headers, pcm_wav(frames=0)),
            (200, headers, pcm_wav(channels=2)),
            (200, headers, pcm_wav(rate=16000)),
            (200, headers, pcm_wav(width=1)),
        ]
        client = self.client()
        for index, (status, hdrs, data) in enumerate(cases):
            with self.subTest(case=index):
                self.relay.reply = (status, hdrs, data)
                with self.assertRaises(DeviceError):
                    client.speak("Subukan muli", turn_id="retry")
                self.player.assert_not_called()
        self.relay.reply = self.good
        result = client.speak("Subukan muli", turn_id="retry")
        self.assertEqual(result.status, "played")
        self.player.assert_called_once()
        self.assertEqual(len(self.relay.requests), len(cases) + 1)

    def test_uncertain_playback_is_not_replayed(self):
        self.player.return_value.wait.return_value = 9
        with self.assertRaisesRegex(DeviceError, "status 9"):
            self.client().speak("Narinig?", turn_id="speaker-error")
        self.assertEqual(self.client().speak("Narinig?", turn_id="speaker-error").status, "duplicate")
        self.player.assert_called_once()

    @unittest.skipUnless(sys.platform.startswith(("linux", "darwin")), "requires a POSIX audio player")
    def test_cli_stdin_one_wav_and_restart(self):
        directory = self.state.parent.parent
        player = directory / ("afplay" if sys.platform == "darwin" else "aplay")
        copy = directory / "heard.wav"
        flags = '' if sys.platform == "darwin" else '[ "$1" = "-q" ] || exit 2\nshift\n'
        player.write_text('#!/bin/sh\n' + flags + 'cat "$1" >> "$HEARD_WAV"\n')
        player.chmod(0o755)
        env = {**os.environ, "GROKBOT_SERVICE_URL": self.url + "/robot", "GROKBOT_STATE_PATH": str(self.state),
               "PATH": str(directory) + os.pathsep + os.environ["PATH"], "HEARD_WAV": str(copy)}
        env.pop("GROKBOT_TOKEN", None)
        cmd = [sys.executable, "-m", "diin.device", "--turn-id", "chat:1", "--mode", "default"]
        for expected in ["played", "duplicate"]:
            run = subprocess.run(cmd, input="Salamat.\nPaalam!", capture_output=True, text=True,
                                 timeout=30, env=env, check=True, cwd=Path(__file__).resolve().parents[1])
            self.assertEqual(json.loads(run.stdout)["status"], expected)
        self.assertEqual(copy.read_bytes(), self.wav)
        self.assertEqual(len(self.relay.requests), 1)
        path, headers, data = self.relay.requests[0]
        self.assertEqual(path, "/robot/speak")
        self.assertNotIn("Authorization", headers)
        self.assertEqual(data, {"text": "Salamat.\nPaalam!", "mode": "default"})


if __name__ == "__main__":
    unittest.main()
