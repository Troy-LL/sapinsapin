import csv
import io
import json
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from scripts import boses_eval as ev


def wav_bytes():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        w.writeframes(b"\x01\x00" * 24)
    return buf.getvalue()


class FixtureClient:
    """Transport fixture only; no human judgments or fixture audio leave tmp."""
    def __init__(self):
        self.checked = False
        self.spoken = []

    def check(self):
        self.checked = True
        return {"ok": True, "voice": "fixture", "model": "fixture"}

    def speak(self, text):
        assert self.checked
        self.spoken.append(text)
        return wav_bytes()


class BosesEvalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name) / "run"
        ev.prepare(self.run_dir)
        self.key = ev.load(self.run_dir / "private/key.json")

    def fill(self, name, answer):
        path = self.run_dir / name
        with path.open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        column = list(rows[0])[-1]
        for i, row in enumerate(rows):
            row[column] = answer(i, row)
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)

    def people(self, **overrides):
        path = self.run_dir / "private/people.json"
        ev.dump(path, {r: {"id": overrides.get(r, r), "native_filipino": True} for r in ev.ROLES})

    def approve(self):
        self.people()
        self.fill("private/language.csv", lambda *_: "yes")

    def test_prepare_cli_offline_blank_scores_even_without_site_packages(self):
        script = ev.ROOT / "scripts/boses_eval.py"
        other = self.run_dir.parent / "fresh"
        subprocess.run([sys.executable, "-S", script, "prepare", other, "--primary", "caps_only"],
                       check=True, cwd=self.run_dir.parent)
        out = subprocess.check_output([sys.executable, "-S", script, "score", other], cwd=self.run_dir.parent)
        report = json.loads(out)
        self.assertEqual(report["primary_treatment"], "caps_only")
        for name in ("reading", "stress", "tone"):
            self.assertEqual(report[name]["status"], "pending")
            self.assertIsNone(report[name]["scores"])
        with self.assertRaises(ValueError):
            ev.prepare(other, primary="hyphen_caps")

    def test_distinct_held_out_sentences_and_blind_packets(self):
        review, stress, tone, reading = ev.sheets(self.key)
        self.assertEqual(len(review), 25)
        self.assertEqual(len(set(r["sentence"] for r in reading)), 10)
        self.assertTrue({r["sentence"] for r in reading}.isdisjoint(r["sentence"] for r in stress))
        self.assertEqual(len(stress), 20)
        self.assertEqual(len(tone), 10)
        self.assertEqual(len({r["id"] for r in stress + tone}), 30)
        self.assertEqual(set(stress[0]), {"id", "sentence", "intended_sense"})
        self.assertEqual(set(tone[0]), {"id"})
        for row in stress + tone:
            self.assertRegex(row["id"], "^[a-f0-9]{32}$")
        for r in self.key["cases"]["stress"]:
            self.assertEqual({c["variant"] for c in self.key["clips"].values() if c["case"] == r["id"]},
                             set(ev.VARIANTS))
        self.assertIn("bukas_open", {r["id"] for r in review})
        self.assertIn("bukas_tomorrow", {r["id"] for r in review})
        sheets = [(self.run_dir / f"blind/tone_{v}.csv").read_text().splitlines() for v in ("a", "b")]
        self.assertCountEqual(*sheets)
        self.assertNotEqual(*sheets)

    def test_blind_reading_uses_actual_dictionary_not_gold_or_acoustic_spelling(self):
        from diin.pronunciation import Review, add_review

        db = self.run_dir / "fixture.sqlite3"
        add_review(db, Review("pito", "pito na ang upuan", "seven", "pi.to", 2, False,
                              "pi-TO", "test fixture", {"note": "synthetic test only"}, True, True))
        ev.predict(self.run_dir, db)
        with (self.run_dir / "reading.csv").open(newline="") as file:
            results = {r["id"]: r["predicted_token"] for r in csv.DictReader(file)}
        self.assertEqual(results.pop("r04"), "pitó")
        self.assertEqual(set(results.values()), {"ABSTAIN"})
        with self.assertRaisesRegex(ValueError, "already recorded"):
            ev.predict(self.run_dir, db)

    def test_primary_only_decides_floor_and_ties_and_regressions_are_reported(self):
        client = FixtureClient()
        ev.render(self.run_dir, client)
        self.assertEqual(client.spoken, [i["text"] for i in self.key["clips"].values()])
        receipt = ev.load(self.run_dir / "render/receipt.json")
        self.assertEqual(receipt["voice"], "fixture")
        self.approve()
        idx = {r["id"]: i for i, r in enumerate(self.key["cases"]["stress"])}

        def judgments(_, row):
            c = self.key["clips"][row["id"]]
            i = idx[c["case"]]
            correct = {"plain": {2, 3}, "tuldik": {0, 1, 3},
                       "hyphen_caps": set(range(5)), "caps_only": set()}
            return "yes" if i in correct[c["variant"]] else "no"

        self.fill("blind/stress.csv", judgments)
        res = ev.score(self.run_dir)["stress"]
        self.assertEqual(res["status"], "failed")  # not the 3-fix exploratory treatment
        primary = dict(res["scores"]["tuldik"])
        self.assertEqual(primary.pop("cases")["regression"], ["puno_tree"])
        self.assertEqual(primary, {"fix": 2, "regression": 1, "tie_both_right": 1, "tie_both_wrong": 1})
        self.assertEqual(res["scores"]["hyphen_caps"]["fix"], 3)
        self.fill("blind/stress.csv", lambda i, r: "yes" if self.key["clips"][r["id"]]["variant"] == "tuldik"
                  else judgments(i, r))
        self.assertEqual(ev.score(self.run_dir)["stress"]["status"], "passed")

    def test_tone_needs_audio_two_distinct_native_listeners_and_eight_each(self):
        self.approve()
        for role, count in (("tone_a", 10), ("tone_b", 7)):
            self.fill(f"blind/{role}.csv", lambda i, _, n=count: "yes" if i < n else "no")
        self.assertIsNone(ev.score(self.run_dir)["tone"]["scores"])  # no audio
        ev.render(self.run_dir, FixtureClient())
        self.people(tone_b=" TONE_A ")
        self.assertEqual(ev.score(self.run_dir)["tone"]["status"], "pending")
        self.people()
        self.assertEqual(ev.score(self.run_dir)["tone"], {
            "status": "failed", "scores": {"tone_a": 10, "tone_b": 7}})
        self.fill("blind/tone_b.csv", lambda i, _: "yes" if i < 8 else "no")
        self.assertEqual(ev.score(self.run_dir)["tone"]["status"], "passed")
        self.fill("blind/tone_b.csv", lambda i, _: "" if i == 9 else "yes")
        self.assertIsNone(ev.score(self.run_dir)["tone"]["scores"])

    def test_reading_is_a_separate_native_gold_check_not_an_acoustic_score(self):
        gold = {r["id"]: r["tuldik"] for r in self.key["cases"]["reading"]}
        self.fill("reading.csv", lambda i, r: unicodedata.normalize("NFD", gold[r["id"]]) if i < 8 else "ABSTAIN")
        self.assertIsNone(ev.score(self.run_dir)["reading"]["scores"])  # no gold approval
        self.approve()
        result = ev.score(self.run_dir)
        self.assertEqual(result["reading"], {"status": "passed",
                         "scores": {"correct": 8, "total": 10, "wrong": ["r09", "r10"]}})
        self.assertIsNone(result["stress"]["scores"])
        self.fill("reading.csv", lambda i, r: gold[r["id"]] if i < 7 else "ABSTAIN")
        self.assertEqual(ev.score(self.run_dir)["reading"]["status"], "failed")
        self.fill("private/language.csv", lambda _, r: "no" if r["id"] == "r01" else "yes")
        self.assertEqual(ev.score(self.run_dir)["reading"]["status"], "invalid")
        self.assertIsNone(ev.score(self.run_dir)["reading"]["scores"])

    def test_failed_render_retries_as_one_packet_and_no_cross_run_ratings(self):
        client = FixtureClient()
        with patch.object(client, "speak", side_effect=[wav_bytes(), b"broken"]):
            with self.assertRaises((wave.Error, EOFError)):
                ev.render(self.run_dir, client)
        self.assertFalse((self.run_dir / "render").exists())
        ev.render(self.run_dir, client)
        with self.assertRaises(ValueError):
            ev.render(self.run_dir, client)
        self.key["primary"] = "hyphen_caps"
        ev.dump(self.run_dir / "private/key.json", self.key)
        with self.assertRaisesRegex(ValueError, "changed"):
            ev.score(self.run_dir)

    def test_clip_ids_cannot_select_paths_outside_the_packet(self):
        clips = self.key["clips"]
        clips["../other"] = clips.pop(next(iter(clips)))
        ev.dump(self.run_dir / "private/key.json", self.key)
        client = FixtureClient()
        with self.assertRaises(ValueError):
            ev.render(self.run_dir, client)
        self.assertFalse(client.checked)

    def test_mixed_ballot_or_changed_audio_cannot_score(self):
        ev.render(self.run_dir, FixtureClient())
        file = next((self.run_dir / "render/audio").glob("*.wav"))
        blob = file.read_bytes()
        file.write_bytes(blob[:-1])
        with self.assertRaisesRegex(ValueError, "changed audio"):
            ev.score(self.run_dir)
        file.write_bytes(blob)
        self.fill("blind/stress.csv", lambda i, r: r.update(id="foreign") or "yes" if i == 0 else "no")
        with self.assertRaisesRegex(ValueError, "foreign row"):
            ev.score(self.run_dir)

    def test_probe_calls_actual_boses_adapter_with_mocked_transport(self):
        from diin.voice.boses import BosesClient, MODEL, VOICE

        blob = wav_bytes()
        with patch.dict("os.environ", {"SAPIN_API_KEY": "fixture"}), patch.object(
            BosesClient, "_request", side_effect=[b'{"ok":true}', json.dumps(
                {"data": [{"id": MODEL, "voices": [VOICE]}]}).encode(), blob]
        ) as transport:
            ev.probe(self.run_dir / "probe.wav", ev.online_client())
        self.assertEqual((self.run_dir / "probe.wav").read_bytes(), blob)
        self.assertEqual(transport.call_args_list[2].args, ("/v1/audio/speech",))
        self.assertEqual(json.loads(transport.call_args_list[2].kwargs["body"])["voice"], VOICE)


if __name__ == "__main__":
    unittest.main()
