import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from diin.lines import read_lines


class ListeningServerTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("scripts.listening_server.get_engine")
        patcher.start()
        self.addCleanup(patcher.stop)
        from scripts.listening_server import app

        self.client = TestClient(app)

    def test_landing_route(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"stress marks for Filipino voices", res.content)

    def test_listener_route(self):
        res = self.client.get("/listen")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Diin listening test", res.content)

    def test_list_lines(self):
        res = self.client.get("/api/lines")
        self.assertEqual(res.status_code, 200)
        lines = res.json()["lines"]
        self.assertGreaterEqual(len(lines), 8)
        self.assertIn("respell_a", lines[0])

    def test_lines_reload_without_restart(self):
        import scripts.listening_server as srv
        from diin.lines import update_line

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lines.csv"
            path.write_text(srv.LINES_CSV.read_text(encoding="utf-8"), encoding="utf-8")
            with patch.object(srv, "LINES_CSV", path):
                tag = "API_RELOAD_TAG"
                update_line(path, "pito_seven", respell_a=tag)
                res = self.client.get("/api/lines")
                row = next(r for r in res.json()["lines"] if r["id"] == "pito_seven")
                self.assertEqual(row["respell_a"], tag)

    def test_synthesize_uses_render(self):
        import scripts.listening_server as srv

        fake = np.zeros(1600, dtype=np.float32)

        def fake_render(text, **kwargs):
            return fake, 16000, '{"test":true}', "0.10s"

        with patch.object(srv, "render_clip", side_effect=fake_render):
            res = self.client.post("/api/synthesize", json={"text": "Kumusta."})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["sample_rate"], 16000)
        self.assertIn("audio_base64", body)

    def test_save_respellings(self):
        import scripts.listening_server as srv

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lines.csv"
            path.write_text(srv.LINES_CSV.read_text(encoding="utf-8"), encoding="utf-8")
            with patch.object(srv, "LINES_CSV", path):
                res = self.client.post(
                    "/api/lines/pito_seven/respellings",
                    json={"respell_a": "SAVE_A", "respell_b": "b", "respell_c": "c"},
                )
                self.assertEqual(res.status_code, 200)
                row = next(r for r in read_lines(path) if r["id"] == "pito_seven")
                self.assertEqual(row["respell_a"], "SAVE_A")


if __name__ == "__main__":
    unittest.main()