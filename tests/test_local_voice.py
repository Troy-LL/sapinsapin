import io
import os
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from diin.grokbot import create_app, select_backend
from diin.voice.boses import BosesError
from diin.voice.local import VOICE_DIR, onnx_parameter_count
from diin.pcm import pcm_frames


def sound(frame):
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        writer.writeframes(frame.to_bytes(2, "little", signed=False))
    return out.getvalue()


class BackendSelectionTests(unittest.TestCase):
    def test_auto_is_local_without_a_key_and_boses_with_one(self):
        self.assertEqual(select_backend(None, "", ""), "local")
        self.assertEqual(select_backend(None, "auto", ""), "local")
        self.assertEqual(select_backend(None, "", "key"), "boses")
        self.assertEqual(select_backend("local", "", "key"), "local")
        self.assertEqual(select_backend("boses", "local", ""), "boses")
        with self.assertRaises(ValueError):
            select_backend("other", "", "")

    def test_missing_key_uses_local_and_keeps_diin_text(self):
        with patch.dict(os.environ, {"SAPIN_API_KEY": "", "GROKBOT_TTS_BACKEND": ""}, clear=False), \
                patch("diin.grokbot.load_voice") as load, \
                patch("diin.grokbot.BosesClient") as boses:
            load.return_value.speak.return_value = sound(3)
            with TestClient(create_app(token=""), base_url="http://localhost") as api:
                res = api.post("/speak", json={"text": "Kumusta ka na?", "mode": "default"})
                info = api.get("/voice")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers["x-grokbot-backend"], "local")
            self.assertEqual(res.headers["x-grokbot-fallback"], "false")
            self.assertEqual(res.content, sound(3))
            load.return_value.speak.assert_called_once_with("Kumusta ka na?")
            boses.assert_not_called()
            self.assertEqual(info.json()["backend"], "local")
            self.assertNotIn("SAPIN", info.text)

    def test_boses_failure_falls_back_and_explicit_local_skips_boses(self):
        with patch.dict(os.environ, {"SAPIN_API_KEY": "fixture", "GROKBOT_TTS_BACKEND": "boses"}), \
                patch("diin.grokbot.load_voice") as load, \
                patch("diin.grokbot.BosesClient") as boses:
            boses.return_value.speak.side_effect = BosesError("Boses down.")
            load.return_value.speak.return_value = sound(4)
            with TestClient(create_app(token=""), base_url="http://localhost") as api:
                res = api.post("/speak", json={"text": "Salamat po."})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers["x-grokbot-backend"], "local")
            self.assertEqual(res.headers["x-grokbot-fallback"], "true")
            load.return_value.speak.assert_called_once_with("Salamat po.")
        with patch.dict(os.environ, {"SAPIN_API_KEY": "fixture", "GROKBOT_TTS_BACKEND": "local"}), \
                patch("diin.grokbot.load_voice") as load, \
                patch("diin.grokbot.BosesClient") as boses:
            load.return_value.speak.return_value = sound(5)
            with TestClient(create_app(token=""), base_url="http://localhost") as api:
                res = api.post("/speak", json={"text": "Salamat po."})
            self.assertEqual((res.status_code, res.headers["x-grokbot-backend"]), (200, "local"))
            boses.assert_not_called()

    def test_both_backends_down_is_an_error_without_audio(self):
        from diin.voice.local import LocalVoiceError
        with patch.dict(os.environ, {"SAPIN_API_KEY": "fixture", "GROKBOT_TTS_BACKEND": ""}), \
                patch("diin.grokbot.load_voice", side_effect=LocalVoiceError("model missing")), \
                patch("diin.grokbot.BosesClient") as boses:
            boses.return_value.speak.side_effect = BosesError("Boses down.")
            with TestClient(create_app(token=""), base_url="http://localhost") as api:
                res = api.post("/speak", json={"text": "Salamat po."})
        self.assertEqual(res.status_code, 502)
        self.assertNotEqual(res.headers.get("content-type"), "audio/wav")
        self.assertIn("Boses down.", res.json()["detail"])
        self.assertIn("model missing", res.json()["detail"])


class ShippedVoiceTests(unittest.TestCase):
    def test_shipped_model_is_under_100m_and_speaks_tagalog_wav(self):
        encoder = VOICE_DIR / "encoder.onnx"
        decoder = VOICE_DIR / "decoder.onnx"
        config_path = VOICE_DIR / "config.json"
        self.assertTrue(encoder.is_file() and decoder.is_file() and config_path.is_file(),
                        "voices/grokbot-tl was not exported")
        import json
        config = json.loads(config_path.read_text())
        vocoder = VOICE_DIR / "vocoder.onnx"
        count = onnx_parameter_count(encoder) + onnx_parameter_count(decoder)
        if vocoder.is_file() and config.get("vocoder") != "griffin-lim":
            count += onnx_parameter_count(vocoder)
        self.assertEqual(count, config["parameter_count"])
        self.assertLess(count, 100_000_000)
        self.assertGreater(count, 100_000)
        from diin.voice.local import clear_voice_cache, load_voice
        clear_voice_cache()
        voice = load_voice()
        wav = voice.speak("Kumusta ka na?")
        frames = pcm_frames(wav)
        self.assertGreater(len(frames), 24000 // 2)
        plain = voice.speak("Pito.")
        marked = voice.speak("Pitó.")
        self.assertNotEqual(plain, marked)
