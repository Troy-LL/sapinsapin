import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from diin.pronunciation import Review, add_review, prepare, reviews

ROOT = Path(__file__).resolve().parents[1]


class PronunciationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "reviews.sqlite"
        # Synthetic decisions to exercise mechanics, not real native/Boses evidence.
        self.seven = Review("pito", "pito ang dala", "seven", "pi.to", 2, False,
                            "pitó", "fixture", {"note": "synthetic"}, True, True)

    def test_identity_if_missing_no_side_effects(self):
        text = "Pito! Café, n\u0303  \u2014 🥭\n"
        self.assertEqual(prepare(text, self.db), text)
        self.assertFalse(self.db.exists())
        self.db.touch()
        self.assertEqual(prepare(text, self.db), text)

    def test_two_senses_and_cases_preserve_surroundings(self):
        add_review(self.db, self.seven)
        add_review(self.db, replace(self.seven, context="tunog ng pito", meaning="whistle",
                                    rendering="píto", stressed_syllable=1))
        text = "“Pito ang dala,” 🥭 sabi niya.\nTunog ng PITO! pItO ang dala. pito."
        out = "“Pitó ang dala,” 🥭 sabi niya.\nTunog ng PÍTO! pItÓ ang dala. pito."
        self.assertEqual(prepare(text, self.db), out)

    def test_same_context_distinct_senses_persist_and_abstain(self):
        second = replace(self.seven, meaning="a different intended sense")
        for r in (self.seven, self.seven, second):
            add_review(self.db, r)
        self.assertEqual(len(reviews(self.db)), 2)
        self.assertEqual(prepare("pito ang dala", self.db), "pito ang dala")

    def test_overlapping_contexts_do_not_vote_or_choose_longest(self):
        add_review(self.db, self.seven)
        add_review(self.db, replace(self.seven, context="parang pito", meaning="whistle", rendering="píto",
                                    stressed_syllable=1))
        self.assertEqual(prepare("Parang pito ang dala. Pito ang dala.", self.db),
                         "Parang pito ang dala. Pitó ang dala.")

    def test_no_matching_substrings_reordered_contexts_or_across_boundaries(self):
        add_review(self.db, self.seven)
        for text in ("pitong ang dala", "mag-pito ang dala", "pitó ang dala", "pito\u2014ang dala",
                     "pito ang may dala", "pito! Ang dala", "pito\nang dala", "pito ang dalawa",
                     "pito ang dala-dala", "pito Ang  dala", "nagpito ang dala", "pito ang dalá",
                     "pito ang dala\u0301", "ang dala ay pito"):
            with self.subTest(text=text):
                self.assertEqual(prepare(text, self.db), text)

    def test_voice_specific_rendering_is_literal_only_for_reviewed_case(self):
        add_review(self.db, replace(self.seven, context="Pito ang dala", rendering="pi-TO"))
        self.assertEqual(prepare("Pito ang DALA; pito ang dala; PITO ang dala.", self.db),
                         "pi-TO ang DALA; pito ang dala; PITO ang dala.")

    def test_title_case_review_does_not_capitalize_a_mid_sentence_word(self):
        add_review(self.db, replace(self.seven, rendering="Pitó"))
        self.assertEqual(prepare("May pito ang dala.", self.db), "May pitó ang dala.")

    def test_explicit_control_can_abstain_without_erasing_other_marks(self):
        add_review(self.db, replace(self.seven, rendering="pito"))
        text = "PiTo ang dala \u2014 pá!"
        self.assertEqual(prepare(text, self.db), text)

    def test_malformed_and_unconfirmed_reviews_never_create_db(self):
        for changes in ({"context": "pito"}, {"context": "pito ang pito"}, {"context": "mag-pito ang anak"},
                        {"context": "pito\nang bata"}, {"meaning": ""}, {"syllables": "pi.t"},
                        {"stressed_syllable": 3}, {"final_glottal_stop": None}, {"reviewer": ""},
                        {"rendering": "pitó ang anak"}, {"rendering": "pitú"}, {"source": {}},
                        {"native_confirmed_meaning_context": False}, {"native_confirmed_boses": False}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                add_review(self.db, replace(self.seven, **changes))
        self.assertFalse(self.db.exists())

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "scripts.review_pronunciation", *map(str, args)],
                              cwd=ROOT, capture_output=True, text=True)

    def test_cli_review_queue_restart_and_provenance(self):
        source = {"split": "train", "document_id": "doc", "source_url": None, "license": "test-license"}
        queue = self.db.with_suffix(".jsonl")
        row = dict(candidate_id="abc", status="needs_native_review", word="puno",
                   context="Puno na ang bus.", source=source)
        queue.write_text(json.dumps(row) + "\n", encoding="utf-8")
        cli_args = ("add", "--dictionary", self.db, "--queue", queue, "--candidate-id", "abc",
                    "--meaning", "full", "--syllables", "pu.no", "--stressed-syllable", "2",
                    "--final-glottal-stop", "yes", "--rendering", "punô", "--reviewer", "test",
                    "--confirm-native-meaning-context")
        self.assertNotEqual(self.cli(*cli_args).returncode, 0)
        self.assertNotEqual(self.cli(*cli_args, "--confirm-native-boses", "--context", "Puno ang bus").returncode, 0)
        self.assertFalse(self.db.exists())
        ok = self.cli(*cli_args, "--confirm-native-boses", "--context", "Puno na ang bus")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        after = self.cli("prepare", "--dictionary", self.db, "Puno na ang bus!")
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertEqual(after.stdout, "Punô na ang bus!\n")
        listing = self.cli("list", "--dictionary", self.db)
        stored = json.loads(listing.stdout)
        self.assertEqual(stored["source"], dict(source, candidate_id="abc"))
        self.assertTrue(stored["final_glottal_stop"])
        self.assertEqual(stored["stressed_syllable"], 2)
        row["source"]["split"] = "test"
        queue.write_text(json.dumps(row), encoding="utf-8")
        self.assertNotEqual(self.cli(*cli_args, "--confirm-native-boses").returncode, 0)


if __name__ == "__main__":
    unittest.main()
