import hashlib
import json
import tempfile
import unittest
from pathlib import Path

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
except ImportError:
    pa = pq = None
else:
    from scripts.corpus_workflow import discover, extract, inventory, main


def doc(id_, text, **fields):
    row = dict(document_id=id_, text=text, language_guess="tl", language_bucket="filipino_casual",
               source_name="fixture", source_type="invented", source_url=f"https://example.invalid/{id_}",
               register="filipino_casual", text_sha256=hashlib.sha256(text.encode()).hexdigest(),
               license="fixture-only", train_only=False, redistribute=False, contamination_verdict="clean",
               metadata_json="{}")
    return dict(row, **fields)


@unittest.skipIf(pa is None, "optional: install requirements-corpus.txt")
class CorpusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def shard(self, split, *docs, part="part"):
        path = self.root / "nested" / split / "subset" / (part + ".parquet")
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(docs), path)
        return path

    def test_inventory_reports_hash_sizes_and_counts_by_split(self):
        train = self.shard("train", doc("1", "fixture"), doc("2", "other"))
        self.shard("validation", doc("3", "never printed"))
        self.shard("test", doc("4", "held-out"))
        result = inventory(discover(self.root))
        self.assertEqual(len(result["shards"]), 3)
        self.assertEqual(result["splits"]["train"]["counts"]["language_bucket"], {"filipino_casual": 2})
        self.assertEqual(result["splits"]["validation"]["rows"], 1)
        record = next(s for s in result["shards"] if s["split"] == "train")
        self.assertEqual(record["bytes"], train.stat().st_size)
        self.assertEqual(record["sha256"], hashlib.sha256(train.read_bytes()).hexdigest())
        self.assertEqual(record["path"], "nested/train/subset/part.parquet")
        self.assertIn("text", record["schema"])
        self.assertNotIn("never printed", json.dumps(result))

    def test_casual_priority_dedup_language_provenance_and_explicit_limit(self):
        meta = {"lineage_source_dataset": "invented", "lineage_source_row_id": "original-id",
                "lineage_source_split": "train", "lineage_source_text_sha1": "original-hash"}
        self.shard("train",
                   doc("formal", "Pito ang dala ng bisita.", language_bucket="filipino_formal"),
                   doc("formal-dup", "PITO ANG DALA.", language_bucket="filipino_formal"),
                   doc("casual", "Pito ang dala!", metadata_json=json.dumps(meta)),
                   doc("other-lang", "Pito rin?", language_guess="ceb"),
                   doc("other-bucket", "Pito pa rin?", language_bucket="taglish"),
                   doc("restricted", "Pito para sa kanila.", train_only=True),
                   doc("compound", "Mag-pito kayo."),
                   doc("contaminated", "Pito sa tabi.", contamination_verdict="flagged"),
                   doc("also-contaminated", "Pito sa gilid.", metadata_json='{"contamination":{"n_overlap_hits":1}}'),
                   doc("upstream-test", "Pito naman ngayon.", metadata_json='{"lineage_source_split":"test"}'))
        self.shard("validation", doc("val", "Baka lang."))
        self.shard("test", doc("test", "Pito mula sa ibang pangkat."))
        shards = discover(self.root)
        queue, stats = extract(shards, ["pito"])
        self.assertEqual([r["source"]["document_id"] for r in queue], ["casual", "formal"])
        self.assertEqual(queue[0]["word"], "pito")
        self.assertEqual(queue[0]["context"], "Pito ang dala!")
        self.assertEqual(queue[0]["status"], "needs_native_review")
        for key in ("candidate_id", "source", "word", "context"):
            self.assertIn(key, queue[0])
        self.assertEqual(queue[0]["source"]["source_url"], "https://example.invalid/casual")
        self.assertEqual(queue[0]["source"]["license"], "fixture-only")
        self.assertEqual(queue[0]["source"]["lineage"], meta)
        self.assertFalse(queue[0]["source"]["train_only"])
        self.assertEqual(stats["skipped"]["excluded_train_only"], 1)
        self.assertFalse(queue[0]["source"]["redistribute"])
        self.assertEqual(queue[0]["source"]["row"], 2)
        self.assertEqual(stats["skipped"]["excluded_contamination_or_upstream_holdout"], 3)
        self.assertEqual(extract(shards, ["pito"], 1)[0], queue[:1])

    def test_heldout_and_duplicate_guards_before_review(self):
        val = doc("val", "Kasama dito ang pito sa dalampasigan ngayon.", language_guess="en",
                  metadata_json='{"lineage_source_text_sha1":"original-hash"}')
        self.shard("validation", val)
        self.shard("test", doc("test", "ANG PITO sa bahay!"))
        self.shard("train",
                   doc("a", "Ang pito sa dalampasigan."),  # inside longer held-out sentence
                   doc("b", " ang PITO SA BAHAY "),  # case/whitespace/punctuation, not byte hash
                   doc("b2", "Narinig ang pito sa bahay nina Lino."),  # whole held-out phrase inside train
                   doc("val", "Pito sa bakuran."),  # same document ID
                   doc("c", "Pito sa kalsada.", source_url=val["source_url"]),
                   doc("d", "Pito sa eskuwela.", text_sha256=val["text_sha256"]),
                   doc("e", "Pito sa kuwarto.", metadata_json='{"lineage_source_text_sha1":"original-hash"}'),
                   doc("clean", "Pito sa ilalim ng unan."),
                   doc("dup", "pito sa ilalim ng unan!"))
        queue, stats = extract(discover(self.root), ["pito"])
        self.assertEqual([r["source"]["document_id"] for r in queue], ["clean"])
        self.assertEqual(stats["skipped"], {"heldout_document": 5, "heldout_context": 2,
                                             "duplicate_document": 1})

    def test_cli_writes_repeatable_queue_only_after_complete_split_check(self):
        self.shard("train", doc("train", "Pito naman doon."))
        args = ["extract", "--root", str(self.root), "--out", str(self.root / "leads.jsonl")]
        out = self.root / "leads.jsonl"
        out.write_text("original")
        with self.assertRaises(SystemExit):
            main(args)
        self.assertEqual(out.read_text(), "original")
        self.shard("validation", doc("val", "Umaga na."))
        self.shard("test", doc("test", "Gabi na."))
        main(args)
        first = out.read_bytes()
        self.assertEqual(json.loads(first)["source"]["split"], "train")
        main(args)
        self.assertEqual(out.read_bytes(), first)
        self.shard("unknown", doc("unknown", "Unlabeled."))
        with self.assertRaisesRegex(ValueError, "split|directory"):
            discover(self.root)


if __name__ == "__main__":
    unittest.main()
