import io
import json
import os
import socket
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import uvicorn
from fastapi.testclient import TestClient

from diin.device import GrokbotClient
from diin.grokbot import create_app
from diin.pronunciation import Review, add_review
from diin.voice.boses import BosesClient, BosesError


def sound(frame):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        w.writeframes(frame.to_bytes(2, "little"))
    return out.getvalue()


class RelayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dictionary = self.root / "dictionary.sqlite3"
        self.synth = Mock(return_value=sound(1))
        app = create_app(dictionary=self.dictionary, synthesize=self.synth, token="")
        self.api = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 5000))
        self.addCleanup(self.api.close)

    def test_dictionary_update_is_immediate_and_modes_share_transport(self):
        text = "Bukas tayo aalis."
        def post(mode):
            return self.api.post("/speak", json={"text": text, "mode": mode})
        self.assertEqual(post("diin").headers["x-diin-changed"], "false")
        # Test fixture only, not a distributed pronunciation or native-listener verdict.
        add_review(self.dictionary, Review(
            word="bukas", context="Bukas tayo aalis", meaning="tomorrow",
            syllables="bu.kas", stressed_syllable=1, final_glottal_stop=False,
            rendering="búkas", reviewer="fixture", source={"kind": "test"},
            native_confirmed_meaning_context=True, native_confirmed_boses=True,
        ))
        res = post("diin")
        self.assertEqual(res.headers["x-diin-changed"], "true")
        self.assertEqual(res.headers["content-type"], "audio/wav")
        self.assertEqual(res.content, sound(1))
        self.synth.assert_called_with("Búkas tayo aalis.")
        post("default")
        self.synth.assert_called_with(text)
        self.api.post("/speak", json={"text": "Bukas na ang pinto."})
        self.synth.assert_called_with("Bukas na ang pinto.")

    def test_default_strips_only_tuldik_and_diin_preserves_provided_marks(self):
        text = "Punô na ang bus, Nin\u0303a. Pito\u0301 pa rin."
        res = self.api.post("/speak", json={"text": text, "mode": "default"})
        self.assertEqual(res.status_code, 200)
        self.synth.assert_called_with("Puno na ang bus, Niña. Pito pa rin.")
        res = self.api.post("/speak", json={"text": text, "mode": "diin"})
        self.assertEqual(res.headers["x-diin-changed"], "false")
        self.synth.assert_called_with("Punô na ang bus, Niña. Pitó pa rin.")

    def test_mark_only_reply_is_rejected_before_synthesis(self):
        res = self.api.post("/speak", json={"text": "\u0301", "mode": "default"})
        self.assertEqual(res.status_code, 422)
        self.synth.assert_not_called()

    def test_host_header_alone_cannot_authorize_remote_speech(self):
        app = create_app(synthesize=self.synth, token="")
        with TestClient(app, base_url="http://localhost", client=("192.0.2.10", 5000)) as remote:
            self.assertEqual(remote.post("/speak", json={"text": "Hi"}).status_code, 403)
        self.synth.assert_not_called()

    def test_invalid_requests_never_reach_provider(self):
        for payload in (None, [], {"text": " "}, {"mode": "default"}, {"text": "\ud800"},
                        {"text": "hi", "model": "other"}, {"text": "hi", "mode": []}):
            res = self.api.post("/speak", content=json.dumps(payload),
                                headers={"Content-Type": "application/json"})
            self.assertIn(res.status_code, (400, 422))
        self.assertEqual(self.api.post("/speak", json={"text": "x"*4097}).status_code, 413)
        self.assertEqual(self.api.post("/speak", content=b"x"*50000,
                                       headers={"content-type":"application/json"}).status_code, 413)
        self.assertEqual(self.api.post("/speak", content="{}").status_code, 415)
        self.assertEqual(self.api.post("/speak", json={"text":"hi"},
                                       headers={"origin":"null"}).status_code, 403)
        self.synth.assert_not_called()

    def test_remote_requires_device_token_and_does_not_expose_files(self):
        with TestClient(create_app(synthesize=self.synth, token="fixture")) as remote:
            self.assertEqual(remote.post("/speak", json={"text":"Hi"}).status_code, 401)
            self.assertEqual(remote.post("/speak", json={"text":"Hi"},
                             headers={"Authorization":"Bearer fixture"}).status_code, 200)
        self.assertEqual(self.api.get("/.env").status_code, 404)
        self.assertEqual(self.api.get("/data/lines.csv").status_code, 404)
        self.assertEqual(self.api.get("/", headers={"host":"untrusted.invalid"}).status_code, 400)
        for route in ("/", "/voice.js", "/voice.css"):
            self.assertEqual(self.api.get(route).status_code, 200)

    def test_failure_is_json_not_an_audio_prefix(self):
        self.synth.side_effect = BosesError("Boses busy.")
        res = self.api.post("/speak", json={"text":"Salamat po!"})
        self.assertEqual((res.status_code, res.json()["detail"]), (502, "Boses busy."))

    def test_corrupt_dictionary_blocks_only_diin(self):
        self.dictionary.write_bytes(b"broken dictionary")
        res = self.api.post("/speak", json={"text": "Pito ang anak."})
        self.assertEqual(res.status_code, 503)
        self.synth.assert_not_called()
        res = self.api.post("/speak", json={"text": "Pito ang anak.", "mode": "default"})
        self.assertEqual(res.status_code, 200)

    def test_one_long_turn_one_ordered_player_launch_over_http(self):
        # Exercise the actual relay/socket, chunker, WAV joiner, device validation,
        # and turn ledger. Only the provider and physical speaker are replaced.
        chunks, launches = [], []
        def generate(path, *, body):
            spec = json.loads(body)
            self.assertEqual((spec["voice"], spec["model"]), ("FIL_0078", "halohalo/tts-fil"))
            chunks.append(spec["input"])
            return sound(len(chunks))
        def launch(path):
            with wave.open(str(path)) as clip:
                launches.append(clip.readframes(clip.getnframes()))
            return Mock(wait=lambda: 0)
        with patch.dict(os.environ, {"SAPIN_API_KEY":"fixture", "GROKBOT_TOKEN":""}), \
                patch.object(BosesClient, "_request", side_effect=generate), \
                socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            app = create_app(dictionary=self.dictionary)
            server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="error"))
            thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
            thread.start()
            client = GrokbotClient(f"http://127.0.0.1:{sock.getsockname()[1]}",
                                   state_path=self.root/"turns.db", launch_player=launch)
            text = "Kumusta ka na? " * 65
            try:
                result = client.speak(text, turn_id="turn-1")
                self.assertEqual(result.status, "played")
                self.assertGreater(result.launch_delay_ms, 0)
                self.assertEqual(client.speak(text, turn_id="turn-1").status, "duplicate")
            finally:
                server.should_exit = True
                thread.join(5)
        self.assertGreater(len(chunks), 1)
        self.assertEqual(" ".join(chunks), text.strip())
        self.assertTrue(all(len(c) <= 450 for c in chunks))
        self.assertEqual(launches, [b"".join(i.to_bytes(2, "little") for i in range(1, len(chunks)+1))])
