import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from diin.lines import read_lines


class PhoneticsServerTests(unittest.TestCase):
    def setUp(self):
        from scripts.phonetics_server import app

        self.client = TestClient(app)

    def test_meta_stays_on_local_filipino(self):
        res = self.client.get("/api/meta")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["backends"], ["local"])
        self.assertEqual(body["default_backend"], "local")
        self.assertEqual(body["active_speaker"], "FIL_0078")
        self.assertFalse(body["show_speaker"])

    def test_lines_carry_the_sheet(self):
        lines = self.client.get("/api/lines").json()["lines"]
        by_id = {row["id"]: row for row in lines}
        self.assertEqual(by_id["pito_seven"]["meaning"], "seven (not whistle)")
        self.assertIn("pi-TO", by_id["pito_seven"]["notes"])
        self.assertIn("bu-HAY", by_id["buhay_alive"]["notes"])
        self.assertIn("a-SO", by_id["aso_smoke"]["notes"])
        self.assertIn("pu-NO", by_id["puno_full"]["notes"])
        self.assertIn("Rhohart", by_id["baka_maybe"]["notes"])
        self.assertIn("warm and polite", by_id["magandang_umaga"]["notes"])
        self.assertIn("evacuation announcement", by_id["lumikas_na"]["notes"])
        self.assertIn("not robotic", by_id["salamat_po"]["notes"])

    def test_saved_clip_plays_without_an_api_key(self):
        import scripts.phonetics_server as srv

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SAPIN_API_KEY", None)
            res = self.client.post("/api/synthesize", json={"text": "Pito ang anak nila."})
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["sample_rate"], 24000)
        self.assertIn("FIL_0078", body["stats"])
        audio = base64.b64decode(body["audio_base64"])
        self.assertEqual(audio, (srv.CLIPS / "pito_seven__default.wav").read_bytes())

    def test_each_saved_spelling_is_its_own_clip(self):
        import scripts.phonetics_server as srv

        row = next(r for r in read_lines(srv.LINES_CSV) if r["id"] == "pito_seven")
        heard = []
        for text in (row["plain"], row["respell_a"], row["respell_b"], row["respell_c"]):
            res = self.client.post("/api/synthesize", json={"text": text})
            self.assertEqual(res.status_code, 200, text)
            heard.append(base64.b64decode(res.json()["audio_base64"]))
        self.assertEqual(len(set(heard)), 4)

    def test_new_spelling_without_a_key_does_not_invent_audio(self):
        with patch.dict(os.environ, {"SAPIN_API_KEY": ""}, clear=False):
            os.environ.pop("SAPIN_API_KEY", None)
            res = self.client.post("/api/synthesize", json={"text": "pi-TOOO ang anak nila."})
        self.assertEqual(res.status_code, 503)
        self.assertNotIn("audio_base64", res.json())

    def test_save_pick_and_respell(self):
        import scripts.phonetics_server as srv

        with tempfile.TemporaryDirectory() as tmp:
            lines = Path(tmp) / "lines.csv"
            results = Path(tmp) / "listener_results.csv"
            lines.write_text(srv.LINES_CSV.read_text(encoding="utf-8"), encoding="utf-8")
            with patch.object(srv, "LINES_CSV", lines), patch.object(srv, "RESULTS_CSV", results):
                saved = self.client.post(
                    "/api/lines/pito_seven/respellings",
                    json={"respell_a": "pi-TO ang anak nila.", "respell_b": "piTO ang anak nila.", "respell_c": "pu-NO"},
                )
                self.assertEqual(saved.status_code, 200)
                row = next(r for r in read_lines(lines) if r["id"] == "pito_seven")
                self.assertEqual(row["respell_c"], "pu-NO")
                missing = self.client.post("/api/picks", json={"tester": "  ", "line_id": "pito_seven", "pick": "respell_a"})
                self.assertEqual(missing.status_code, 400)
                pick = self.client.post(
                    "/api/picks",
                    json={
                        "tester": "Rhohart",
                        "line_id": "pito_seven",
                        "pick": "respell_a",
                        "chosen_text": "pi-TO ang anak nila.",
                        "note": "A says pi-TO",
                        "backend": "local",
                    },
                )
                self.assertEqual(pick.status_code, 200)
                text = results.read_text(encoding="utf-8")
                self.assertIn("Rhohart", text)
                self.assertIn("A says pi-TO", text)


if __name__ == "__main__":
    unittest.main()
