"""Lexicon lookup and unambiguous tuldik marking."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from diin.lexicon import (
    COLUMNS,
    is_ambiguous,
    lookup,
    mark_unambiguous,
)
from diin.lexicon import Lexicon
from diin.lexicon.kaikki import rows_for_entry
from diin.lexicon.orthography import apply_stress, classify_marked, join_vowelless

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "lexicon_min.tsv"
LEXICON = ROOT / "data" / "lexicon" / "diin.tsv"
HOMOGRAPHS = ROOT / "data" / "lexicon" / "homographs.tsv"


def _builder():
    path = ROOT / "scripts" / "build_lexicon.py"
    spec = importlib.util.spec_from_file_location("build_lexicon", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OrthographyTests(unittest.TestCase):
    def test_stress_classes(self):
        self.assertEqual(classify_marked("bata"), ("penult", 0, "malumay"))
        self.assertEqual(classify_marked("batà"), ("penult", 1, "malumi"))
        self.assertEqual(classify_marked("batá"), ("final", 0, "mabilis"))
        self.assertEqual(classify_marked("pitó"), ("final", 0, "mabilis"))
        self.assertEqual(classify_marked("tubô"), ("final", 1, "maragsa"))
        self.assertEqual(classify_marked("buháy"), ("final", 0, "mabilis"))
        # Acute on a non-final vowel is explicit non-final stress, no glottal.
        self.assertEqual(classify_marked("Kuwáit"), ("penult", 0, "malumay"))

    def test_apply_stress_preserves_case(self):
        self.assertEqual(apply_stress("Mesa", "mesá"), "Mesá")
        self.assertEqual(apply_stress("MESA", "mesá"), "MESÁ")
        self.assertEqual(apply_stress("mesa", "mesá"), "mesá")
        self.assertEqual(apply_stress("Kumusta", "kumustá"), "Kumustá")

    def test_join_vowelless_hyphenation(self):
        self.assertEqual(join_vowelless("m.ga"), "mga")
        self.assertEqual(join_vowelless("ba.y"), "bay")


class FixtureLexiconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lex = Lexicon.load(FIXTURE)

    def test_bata_is_ambiguous(self):
        self.assertTrue(self.lex.is_ambiguous("bata"))
        self.assertTrue(self.lex.is_ambiguous("Bata"))
        self.assertTrue(self.lex.is_ambiguous("batà"))
        forms = {item.marked for item in self.lex.lookup("bata")}
        self.assertEqual(forms, {"bata", "batà", "batá"})

    def test_single_form_is_marked(self):
        self.assertFalse(self.lex.is_ambiguous("mesa"))
        result = self.lex.mark_unambiguous("Mesa ang bata.")
        self.assertEqual(result.marked, "Mesá ang bata.")
        self.assertEqual(result.text, "Mesa ang bata.")
        self.assertEqual(len(result.changed), 1)
        self.assertEqual(result.changed[0].index, 0)
        self.assertEqual(result.changed[0].surface, "Mesa")
        self.assertEqual(result.changed[0].marked, "Mesá")
        self.assertEqual(result.changed[0].stress_class, "mabilis")
        self.assertEqual(result.changed[0].source, "wiktionary")
        self.assertEqual(len(result.ambiguous), 1)
        self.assertEqual(result.ambiguous[0].index, 2)
        self.assertEqual(result.ambiguous[0].word, "bata")
        self.assertEqual(
            {item.marked for item in result.ambiguous[0].candidates},
            {"bata", "batà", "batá"},
        )

    def test_casing_and_punctuation_preserved(self):
        result = self.lex.mark_unambiguous('  "MESA", mesa!  ')
        self.assertEqual(result.marked, '  "MESÁ", mesá!  ')
        self.assertEqual(result.changed[0].surface, '"MESA",')
        self.assertEqual(result.changed[0].marked, '"MESÁ",')
        self.assertEqual(result.changed[1].surface, "mesa!")
        self.assertEqual(result.changed[1].marked, "mesá!")

    def test_unknown_word_is_missing_not_ambiguous(self):
        result = self.lex.mark_unambiguous("Xyz mesa.")
        self.assertEqual(result.marked, "Xyz mesá.")
        self.assertEqual(result.missing[0].word, "xyz")
        self.assertEqual(result.ambiguous, ())

    def test_unmarked_single_form_is_not_a_change(self):
        result = self.lex.mark_unambiguous("Ang.")
        self.assertEqual(result.marked, "Ang.")
        self.assertEqual(result.changed, ())
        self.assertEqual(result.ambiguous, ())
        self.assertEqual(result.missing, ())

    def test_module_functions_take_a_lexicon(self):
        self.assertTrue(is_ambiguous("bata", lexicon=self.lex))
        self.assertEqual(mark_unambiguous("mesa", lexicon=self.lex).marked, "mesá")
        self.assertEqual({item.marked for item in lookup("mesa", lexicon=self.lex)}, {"mesá"})

    def test_living_source_overrides_same_spelling(self):
        rows = [
            {
                "word": "pita",
                "marked": "pitó",
                "syllables": "pi.to",
                "stress": "final",
                "glottal": "0",
                "class": "mabilis",
                "gloss": "seven",
                "lang": "tl",
                "source": "wiktionary",
                "audio": "",
                "pos": "num",
                "ipa": "",
            },
            {
                "word": "pita",
                "marked": "pitó",
                "syllables": "pi.to",
                "stress": "final",
                "glottal": "0",
                "class": "mabilis",
                "gloss": "the number",
                "lang": "tl",
                "source": "native:lola",
                "audio": "",
                "pos": "num",
                "ipa": "",
            },
            {
                "word": "pita",
                "marked": "pita",
                "syllables": "pi.to",
                "stress": "penult",
                "glottal": "0",
                "class": "malumay",
                "gloss": "whistle",
                "lang": "tl",
                "source": "wiktionary",
                "audio": "",
                "pos": "noun",
                "ipa": "",
            },
        ]
        lex = Lexicon.from_rows(rows)
        self.assertTrue(lex.is_ambiguous("pita"))
        by_form = {item.marked: item for item in lex.lookup("pita")}
        self.assertEqual(by_form["pitó"].source, "native:lola")
        self.assertEqual(by_form["pitó"].gloss, "the number")
        self.assertEqual(by_form["pita"].gloss, "whistle")


class BuildRowTests(unittest.TestCase):
    def test_canonical_grave_is_malumi(self):
        entry = {
            "word": "bata",
            "lang_code": "tl",
            "pos": "noun",
            "forms": [{"form": "batà", "tags": ["canonical"]}],
            "senses": [{"glosses": ["child; kid"]}],
            "hyphenations": [{"parts": ["ba‧ta"]}],
            "sounds": [{"ipa": "/ˈbataʔ/", "tags": ["Standard-Tagalog"]}],
        }
        rows = rows_for_entry(entry)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["word"], "bata")
        self.assertEqual(row["marked"], "batà")
        self.assertEqual(row["class"], "malumi")
        self.assertEqual(row["stress"], "penult")
        self.assertEqual(row["glottal"], "1")
        self.assertEqual(row["syllables"], "ba.ta")
        self.assertEqual(row["ipa"], "/ˈbataʔ/")
        self.assertEqual(row["pos"], "noun")
        self.assertEqual(row["source"], "wiktionary")
        self.assertEqual(row["gloss"], "child; kid")

    def test_missing_canonical_is_unmarked_headword(self):
        entry = {
            "word": "pito",
            "lang_code": "tl",
            "pos": "noun",
            "senses": [{"glosses": ["whistle (device)"]}],
            "hyphenations": [{"parts": ["pi‧to"]}],
            "sounds": [{"ipa": "/ˈpito/", "tags": ["Standard-Tagalog"]}],
        }
        rows = rows_for_entry(entry)
        self.assertEqual(rows[0]["marked"], "pito")
        self.assertEqual(rows[0]["class"], "malumay")
        self.assertEqual(rows[0]["syllables"], "pi.to")

    def test_leading_apostrophe_is_not_a_second_stress(self):
        entry = {
            "word": "ng",
            "lang_code": "tl",
            "pos": "particle",
            "forms": [
                {"form": "'ng", "tags": ["canonical"]},
                {"form": "ng", "tags": ["canonical"]},
            ],
            "senses": [{"glosses": ["of"]}],
            "hyphenations": [{"parts": ["ng"]}],
            "sounds": [{"ipa": "/naŋ/"}],
        }
        rows = rows_for_entry(entry)
        self.assertEqual({row["marked"] for row in rows}, {"ng"})
        self.assertTrue(all("'" not in row["marked"] for row in rows))

    def test_mga_hyphenation_joins(self):
        entry = {
            "word": "mga",
            "lang_code": "tl",
            "pos": "particle",
            "senses": [{"glosses": ["plural"]}],
            "hyphenations": [{"parts": ["m‧ga"]}],
            "sounds": [{"ipa": "/maˈŋa/"}],
        }
        self.assertEqual(rows_for_entry(entry)[0]["syllables"], "mga")

    def test_phrases_and_other_languages_are_skipped(self):
        phrase = {"word": "ngayon din", "lang_code": "tl", "pos": "adv", "senses": [{"glosses": ["right now"]}]}
        ceb = {"word": "pito", "lang_code": "ceb", "pos": "num", "senses": [{"glosses": ["seven"]}]}
        self.assertEqual(rows_for_entry(phrase), [])
        self.assertEqual(rows_for_entry(ceb), [])

    def test_rebuild_preserves_reviews_and_refreshes_homographs(self):
        builder = _builder()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "dump.jsonl"
            output = Path(tmp) / "diin.tsv"
            homographs = Path(tmp) / "homographs.tsv"
            entry = {"word": "bata", "lang_code": "tl", "pos": "noun",
                     "senses": [{"glosses": ["old definition"]}]}
            source.write_text(json.dumps(entry), encoding="utf-8")
            reviewed = FIXTURE.read_text(encoding="utf-8").replace(
                "wiktionary\t\tnoun\t/ˈbata/", "native:a\ta.wav\tnoun\t/ˈbata/"
            ).replace("child\ttl\twiktionary", "child\ttl\telder:b")
            output.write_text(reviewed, encoding="utf-8")
            for _ in range(2):
                stats = builder.build(source, output, homographs, "tl")
                self.assertEqual(stats["lexicon_rows"], 2)
                forms = Lexicon.load(output).lookup("bata")
                self.assertEqual([(c.source, c.audio) for c in forms],
                                 [("native:a", "a.wav"), ("elder:b", "")])
                index = homographs.read_text(encoding="utf-8")
                self.assertIn("bata\t2\t", index)
                self.assertIn("house gown", index)
                self.assertIn("child", index)
                self.assertNotIn("old definition", index)

    def test_rebuild_refuses_malformed_lexicon_before_replacing_files(self):
        builder = _builder()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "dump.jsonl"
            output = Path(tmp) / "diin.tsv"
            homographs = Path(tmp) / "homographs.tsv"
            source.write_text("", encoding="utf-8")
            homographs.write_text("previous", encoding="utf-8")
            for damaged in ["word\tmarked\n", FIXTURE.read_text(encoding="utf-8") + "bata\tbatà\n"]:
                output.write_text(damaged, encoding="utf-8")
                with self.assertRaises(ValueError):
                    builder.build(source, output, homographs, "tl")
                self.assertEqual(output.read_text(encoding="utf-8"), damaged)
                self.assertEqual(homographs.read_text(encoding="utf-8"), "previous")

    def test_cebuano_cli_leaves_both_tagalog_files_untouched(self):
        builder = _builder()
        with tempfile.TemporaryDirectory() as tmp:
            builder.ROOT = Path(tmp)
            folder = builder.ROOT / "data" / "lexicon"
            folder.mkdir(parents=True)
            dump = builder.ROOT / "ceb.jsonl"
            dump.write_text(json.dumps({"word": "pito", "lang_code": "ceb", "pos": "num"}),
                            encoding="utf-8")
            builder.DEFAULT_CACHE["ceb"] = dump
            for name in ("diin.tsv", "homographs.tsv"):
                (folder / name).write_bytes(FIXTURE.read_bytes())
            with patch("sys.argv", ["build_lexicon.py", "--lang", "ceb"]):
                builder.main()
            for name in ("diin.tsv", "homographs.tsv"):
                self.assertEqual((folder / name).read_bytes(), FIXTURE.read_bytes())
            self.assertEqual(Lexicon.load(folder / "diin-ceb.tsv").lookup("pito")[0].lang, "ceb")
            self.assertTrue((folder / "homographs-ceb.tsv").exists())

    def test_rebuild_refuses_identical_output_paths(self):
        builder = _builder()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "dump.jsonl"
            source.write_text("", encoding="utf-8")
            output = Path(tmp) / "diin.tsv"
            output.write_bytes(FIXTURE.read_bytes())
            with self.assertRaises(ValueError):
                builder.build(source, output, output, "tl")
            self.assertEqual(output.read_bytes(), FIXTURE.read_bytes())

    def test_build_writes_tsv(self):
        builder = _builder()
        entry = {
            "word": "mesa",
            "lang_code": "tl",
            "pos": "noun",
            "forms": [{"form": "mesá", "tags": ["canonical"]}],
            "senses": [{"glosses": ["table"]}],
            "hyphenations": [{"parts": ["me‧sa"]}],
            "sounds": [{"ipa": "/meˈsa/"}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "mini.jsonl"
            source.write_text(json.dumps(entry) + "\n", encoding="utf-8")
            output = folder / "diin.tsv"
            homographs = folder / "homographs.tsv"
            stats = builder.build(source, output, homographs, "tl")
            self.assertEqual(stats["lexicon_rows"], 1)
            self.assertEqual(stats["homographs"], 0)
            text = output.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("\t".join(COLUMNS) + "\n"))
            self.assertIn("mesá", text)
            lex = Lexicon.load(output)
            self.assertEqual(lex.mark_unambiguous("Mesa.").marked, "Mesá.")


class RealLexiconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lex = Lexicon.load(LEXICON)

    def test_header_and_size(self):
        header = LEXICON.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(header.split("\t"), list(COLUMNS))
        # Keep the committed TSV small enough to review.
        self.assertLess(LEXICON.stat().st_size, 5_000_000)

    def test_bata_homograph(self):
        self.assertTrue(self.lex.is_ambiguous("bata"))
        by_form = {item.marked: item for item in self.lex.lookup("bata")}
        self.assertEqual(set(by_form), {"bata", "batà", "batá"})
        self.assertEqual(by_form["batà"].stress_class, "malumi")
        self.assertTrue(by_form["batà"].glottal)
        self.assertEqual(by_form["batà"].stress, "penult")
        self.assertIn("child", by_form["batà"].gloss)
        self.assertEqual(by_form["batá"].stress_class, "mabilis")
        self.assertFalse(by_form["batá"].glottal)
        self.assertEqual(by_form["bata"].stress_class, "malumay")
        result = self.lex.mark_unambiguous("Bata, bata.")
        self.assertEqual(result.marked, "Bata, bata.")
        self.assertEqual(result.changed, ())
        self.assertEqual(len(result.ambiguous), 2)

    def test_kumusta_is_marked_and_casing_kept(self):
        self.assertFalse(self.lex.is_ambiguous("kumusta"))
        one = self.lex.lookup("kumusta")
        self.assertEqual(len(one), 1)
        self.assertEqual(one[0].marked, "kumustá")
        self.assertEqual(one[0].stress_class, "mabilis")
        result = self.lex.mark_unambiguous("Kumusta, bata.")
        self.assertEqual(result.marked, "Kumustá, bata.")
        self.assertEqual(result.changed[0].surface, "Kumusta,")
        self.assertEqual(result.changed[0].marked, "Kumustá,")
        self.assertEqual(result.changed[0].index, 0)
        self.assertEqual(result.ambiguous[0].word, "bata")
        shouted = self.lex.mark_unambiguous('  "KUMUSTA"!  ')
        self.assertEqual(shouted.marked, '  "KUMUSTÁ"!  ')

    def test_ng_clitic_spelling_is_one_form(self):
        self.assertFalse(self.lex.is_ambiguous("ng"))
        result = self.lex.mark_unambiguous("ng bata")
        self.assertEqual(result.marked, "ng bata")
        self.assertEqual(result.changed, ())
        self.assertEqual(result.ambiguous[0].word, "bata")

    def test_famous_pairs(self):
        pairs = {
            "pito": {"pito", "pitó"},
            "buhay": {"buhay", "buháy"},
            "aso": {"aso", "asó"},
        }
        for word, forms in pairs.items():
            self.assertEqual({item.marked for item in self.lex.lookup(word)}, forms, word)
            self.assertTrue(self.lex.is_ambiguous(word), word)

    def test_homograph_list_has_bata(self):
        line = ""
        for raw in HOMOGRAPHS.read_text(encoding="utf-8").splitlines():
            if raw.startswith("bata\t"):
                line = raw
                break
        self.assertTrue(line)
        self.assertIn("batà", line)
        self.assertIn("batá", line)
        self.assertTrue(line.startswith("bata\t3\t"))


if __name__ == "__main__":
    unittest.main()
