"""Inventory local Filipino Parquet shards or build a private train-only review queue."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from tempfile import NamedTemporaryFile

import pyarrow.parquet as pq

SPLITS = ("train", "validation", "test")
BUCKETS = ("filipino_casual", "filipino_formal")
HOMOGRAPHS = ("aso", "baka", "bata", "buhay", "bukas", "galing", "pala", "pito", "puno", "suka")
PROVENANCE = ("document_id", "source_name", "source_url", "source_type", "license",
              "text_sha256", "redistribute", "train_only", "language_guess", "language_bucket",
              "register", "dialect", "code_mix_type", "is_synthetic", "contamination_verdict")
REQUIRED = {"text", "document_id", "source_name", "source_url", "license", "language_guess",
            "language_bucket", "contamination_verdict"}
COUNTS = ("language_guess", "language_bucket", "register", "contamination_verdict")
WORD = re.compile(r"[\w\u0300-\u036f]+(?:[-‐‑'’][\w\u0300-\u036f]+)*")
SENTENCE = re.compile(r"[^.!?。！？\r\n]+[.!?。！？]*")
RADIUS = 4


def fold(text):
    return unicodedata.normalize("NFC", text).casefold()


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Shard:
    root: Path
    path: Path
    split: str

    @property
    def name(self):
        return self.path.relative_to(self.root).as_posix()

    @cached_property
    def sha256(self):
        sha = hashlib.sha256()
        with self.path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                sha.update(block)
        return sha.hexdigest()


def discover(root):
    shards = []
    for path in sorted(root.rglob("*.parquet")):
        parts = path.relative_to(root).parts[:-1]
        splits = {p.removeprefix("split=") for p in parts} & set(SPLITS)
        if len(splits) != 1:
            raise ValueError(f"{path.name}: expected exactly one train/validation/test directory")
        shards.append(Shard(root, path, splits.pop()))
    if not shards:
        raise ValueError("No .parquet shards found below the corpus root")
    return shards


def inventory(shards):
    result = {"splits": {s: {"shards": 0, "rows": 0, "counts": {}} for s in SPLITS}, "shards": []}
    for shard in shards:
        with pq.ParquetFile(shard.path) as file:
            split = result["splits"][shard.split]
            columns = [c for c in COUNTS if c in file.schema_arrow.names]
            for batch in file.iter_batches(batch_size=512, columns=columns):
                for col in columns:
                    totals = split["counts"].setdefault(col, Counter())
                    totals.update("<null>" if v is None else v for v in batch.column(col).to_pylist())
            n = file.metadata.num_rows
            split["shards"] += 1
            split["rows"] += n
            result["shards"].append({"path": shard.name, "split": shard.split, "rows": n,
                                     "bytes": shard.path.stat().st_size, "sha256": shard.sha256,
                                     "schema": {f.name: str(f.type) for f in file.schema_arrow}})
    return result


def rows(shard):
    with pq.ParquetFile(shard.path) as file:
        names = set(file.schema_arrow.names)
        missing = REQUIRED - names
        if missing:
            raise ValueError(f"{shard.name}: missing {', '.join(sorted(missing))}")
        columns = sorted((set(PROVENANCE) | {"text", "metadata_json"}) & names)
        for batch in file.iter_batches(batch_size=128, columns=columns):
            yield from batch.to_pylist()


def metadata(row):
    raw = row.get("metadata_json")
    return json.loads(raw) if raw else {}


def doc_keys(row, meta):
    # Hash supplied identities and normalized text independently. IDs from an
    # upstream row are only meaningful inside its dataset/config/split.
    keys = {(k, row[k]) for k in ("document_id", "text_sha256", "source_url") if row.get(k)}
    if row.get("text"):
        keys.add(("canonical", digest(" ".join(WORD.findall(fold(row["text"]))))))
    if meta.get("lineage_source_text_sha1"):
        keys.add(("source_sha1", meta["lineage_source_text_sha1"]))
    if meta.get("lineage_source_dataset") and meta.get("lineage_source_row_id") is not None:
        keys.add(tuple(meta.get("lineage_source_" + k) for k in ("dataset", "config", "split", "row_id")))
    return keys


def windows(text, targets):
    """Bounded contiguous excerpts with original punctuation, never across sentences."""
    for sentence in SENTENCE.finditer(text):
        chunk = sentence[0]
        words = list(WORD.finditer(chunk))
        keys = [fold(w[0]) for w in words]
        for i, key in enumerate(keys):
            if key not in targets:
                continue
            a, b = max(0, i - RADIUS), min(len(words), i + RADIUS + 1)
            if b - a < 2:
                continue
            start = words[a].start() if a else 0
            end = words[b - 1].end() if b < len(words) else len(chunk)
            excerpt = chunk[start:end].strip()
            yield key, tuple(keys[a:i]), tuple(keys[i + 1:b]), excerpt


class HeldOut:
    def __init__(self, shards, targets):
        self.docs = set()
        self.windows = defaultdict(set)
        self.by_shape = {}
        for shard in shards:
            if shard.split == "train":
                continue
            for row in rows(shard):
                self.docs.update(doc_keys(row, metadata(row)))
                for key, left, right, _ in windows(row["text"] or "", targets):
                    self.windows[key].add((left, right))

    def contains(self, key, left, right):
        # Also catch a short train excerpt copied *inside* a longer held-out
        # sentence. Compare ordered whole words at the same target position.
        n, m = len(left), len(right)
        shape = key, n, m
        if shape not in self.by_shape:
            self.by_shape[shape] = {
                (a[-n:] if n else (), b[:m]) for a, b in self.windows[key]
                if len(a) >= n and len(b) >= m
            }
        if (left, right) in self.by_shape[shape]:
            return True
        # Conversely, a short held-out phrase can be embedded in the training
        # excerpt. Check the bounded subwindows anchored on this target only.
        return any((left[-i:] if i else (), right[:j]) in self.windows[key]
                   for i in range(n + 1) for j in range(m + 1) if i + j)


def extract(shards, targets=HOMOGRAPHS, per_word=20):
    """Return bounded native-review leads and aggregate skip counts, never labels."""
    if not set(SPLITS) <= {s.split for s in shards}:
        raise ValueError("Supply local shards from all three splits to check held-out overlap")
    targets = {fold(word.strip()) for word in targets}
    if not targets or not all(word.isalpha() for word in targets) or per_word < 1:
        raise ValueError("Specify single target words and a positive per-word limit")
    held = HeldOut(shards, targets)
    seen_docs, seen_contexts = set(), set()
    accepted, stats = Counter(), Counter()
    queue = []
    for bucket in BUCKETS:  # no formal example can displace an eligible casual one
        for shard in shards:
            if shard.split != "train":
                continue
            for index, row in enumerate(rows(shard)):
                if row["language_guess"] != "tl" or row["language_bucket"] != bucket:
                    continue
                if row.get("train_only") is True:
                    stats["excluded_train_only"] += 1
                    continue
                meta = metadata(row)
                check = meta.get("contamination") or {}
                if (row["contamination_verdict"] not in (None, "", "clean")
                        or check.get("verdict") not in (None, "", "clean")
                        or check.get("n_overlap_hits", 0) or
                        fold(meta.get("lineage_source_split") or "") in {"validation", "test", "dev", "val"}):
                    stats["excluded_contamination_or_upstream_holdout"] += 1
                    continue
                if not row["text"] or not row["document_id"]:
                    stats["missing_text_or_id"] += 1
                    continue
                ids = doc_keys(row, meta)
                if ids & held.docs or ids & seen_docs:
                    stats["heldout_document" if ids & held.docs else "duplicate_document"] += 1
                    continue
                seen_docs.update(ids)
                for word, left, right, excerpt in windows(row["text"], targets):
                    key = (word, left, right)
                    if key in seen_contexts or accepted[word] >= per_word:
                        continue
                    if held.contains(*key):
                        stats["heldout_context"] += 1
                        continue
                    seen_contexts.add(key)
                    accepted[word] += 1
                    source = {k: row.get(k) for k in PROVENANCE}
                    source.update(split=shard.split, shard=shard.name, shard_sha256=shard.sha256, row=index,
                                  lineage={k: v for k, v in meta.items() if k.startswith("lineage_source_")})
                    candidate_id = digest(json.dumps([shard.sha256, index, word, left, right], ensure_ascii=False))
                    queue.append({"candidate_id": candidate_id, "status": "needs_native_review",
                                  "word": word, "context": excerpt, "source": source})
    return queue, {"accepted": dict(accepted), "skipped": dict(stats)}


def write_json(path, records, lines=False):
    # Never leave half a queue/manifest after a read or serialization error.
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as out:
        tmp = Path(out.name)
        try:
            if lines:
                for record in records:
                    out.write(json.dumps(record, ensure_ascii=False) + "\n")
            else:
                json.dump(records, out, ensure_ascii=False, indent=2)
                out.write("\n")
            out.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("inventory", "extract"):
        sub = cmds.add_parser(cmd)
        sub.add_argument("--root", type=Path, required=True, help="Local root above split directories")
        sub.add_argument("--out", type=Path, required=True, help="Local manifest (.json) or queue (.jsonl)")
    sub.add_argument("--words", nargs="+", default=HOMOGRAPHS)
    sub.add_argument("--per-word", type=int, default=20)
    args = parser.parse_args(argv)
    if args.out.suffix != (".json" if args.cmd == "inventory" else ".jsonl"):
        parser.error("--out must be a .json inventory or .jsonl candidate queue")
    try:
        shards = discover(args.root)
        if args.cmd == "inventory":
            result = inventory(shards)
            write_json(args.out, result)
            summary = {k: v["rows"] for k, v in result["splits"].items()}
        else:
            queue, summary = extract(shards, args.words, args.per_word)
            write_json(args.out, queue, lines=True)
        print(json.dumps(summary, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
