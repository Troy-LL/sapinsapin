#!/usr/bin/env python3
"""Build the Diin stress lexicon from a Kaikki (Wiktextract) JSONL dump.

Writes `data/lexicon/diin.tsv` (one row per stressed form and sense group)
and `data/lexicon/homographs.tsv` (bare forms with two or more stressed forms).

The raw JSONL is large and stays out of git. Pass a local path or let the
script download the Tagalog dump into `scratch/`.

    python3 scripts/build_lexicon.py
    python3 scripts/build_lexicon.py --input scratch/kaikki.org-dictionary-Tagalog.jsonl
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from diin.lexicon import COLUMNS, is_living  # noqa: E402
from diin.lexicon.kaikki import rows_for_entry, scout_counts  # noqa: E402
from diin.lexicon.orthography import class_rank, nfc  # noqa: E402

TAGALOG_URL = "https://kaikki.org/dictionary/Tagalog/kaikki.org-dictionary-Tagalog.jsonl"
CEBUANO_URL = "https://kaikki.org/dictionary/Cebuano/kaikki.org-dictionary-Cebuano.jsonl"
DEFAULT_CACHE = {
    "tl": ROOT / "scratch" / "kaikki.org-dictionary-Tagalog.jsonl",
    "ceb": ROOT / "scratch" / "kaikki.org-dictionary-Cebuano.jsonl",
}
DEFAULT_URL = {"tl": TAGALOG_URL, "ceb": CEBUANO_URL}


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "diin-lexicon/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response, tmp.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
        tmp.replace(dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    print(f"saved {dest} ({dest.stat().st_size} bytes)")


def resolve_input(path: Path | None, lang: str, url: str | None) -> Path:
    if path is not None:
        if not path.is_file():
            raise SystemExit(f"input not found: {path}")
        return path
    cache = DEFAULT_CACHE.get(lang, ROOT / "scratch" / f"kaikki-{lang}.jsonl")
    if cache.is_file() and cache.stat().st_size > 0:
        print(f"using {cache}")
        return cache
    download(url or DEFAULT_URL.get(lang, TAGALOG_URL), cache)
    return cache


def _clean_field(value: str) -> str:
    return " ".join(str(value).split())


def reviewed_rows(path: Path) -> list[dict]:
    """Read edits before rebuilding. Never discard an unrecognized row."""
    if not path.exists():
        return []
    reviews = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter="\t", strict=True)
        if reader.fieldnames != list(COLUMNS):
            raise ValueError(f"{path}: unexpected lexicon header")
        for row in reader:
            if None in row or None in row.values() or not row["word"].strip() or not row["marked"].strip():
                raise ValueError(f"{path}:{reader.line_num}: malformed lexicon row")
            if is_living(row["source"]):
                row["marked"] = nfc(row["marked"])
                reviews.append(row)
            elif row["source"] != "wiktionary":
                raise ValueError(f"{path}:{reader.line_num}: unknown source")
    return reviews


def dedupe(rows: list[dict]) -> list[dict]:
    chosen: dict[tuple[str, str, str, str], dict] = {}
    for row in rows:
        key = (row["word"], row["marked"], row["pos"], row["gloss"])
        current = chosen.get(key)
        if current is None or (not current.get("ipa") and row.get("ipa")):
            chosen[key] = row
    ordered = list(chosen.values())
    ordered.sort(key=lambda row: (row["word"], class_rank(row["class"]), row["marked"], row["pos"], row["gloss"]))
    return ordered


def format_candidates(by_marked: dict[str, list[dict]]) -> str:
    def sort_key(marked: str) -> tuple:
        sample = by_marked[marked][0]
        return (class_rank(sample.get("class") or ""), marked)

    parts: list[str] = []
    for marked in sorted(by_marked, key=sort_key):
        bits: list[str] = []
        seen: set[tuple[str, str]] = set()
        for row in by_marked[marked]:
            gloss = (row.get("gloss") or "").split("|")[0].strip()
            gloss = gloss.replace("||", "/").strip()
            pos = (row.get("pos") or "").strip()
            identity = (gloss, pos)
            if identity in seen:
                continue
            seen.add(identity)
            if gloss and pos:
                bits.append(f"{gloss} ({pos})")
            elif gloss:
                bits.append(gloss)
            elif pos:
                bits.append(f"({pos})")
            if len(bits) >= 4:
                break
        gloss_text = "; ".join(bits)
        parts.append(f"{marked} = {gloss_text}" if gloss_text else marked)
    return " || ".join(parts)


def write_tsv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(COLUMNS),
            delimiter="\t",
            lineterminator="\n",
            extrasaction="ignore",
        )
        writer.writeheader()
        for row in rows:
            if is_living(row["source"]):
                writer.writerow(row)
            else:
                writer.writerow({column: _clean_field(row.get(column, "")) for column in COLUMNS})


def write_homographs(path: Path, rows: list[dict]) -> int:
    grouped: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["word"]][row["marked"]].append(row)
    lines = []
    for word in sorted(grouped):
        forms = grouped[word]
        if len(forms) < 2:
            continue
        lines.append({"word": word, "n_forms": str(len(forms)), "candidates": format_candidates(forms)})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["word", "n_forms", "candidates"],
            delimiter="\t",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(lines)
    return len(lines)


def build(input_path: Path, output: Path, homographs: Path, lang: str) -> dict:
    if output.resolve() == homographs.resolve():
        raise ValueError("Lexicon and homographs must use separate output paths")
    rows: list[dict] = []
    distinct_words: set[str] = set()
    accented_forms: set[str] = set()
    accented_by_word: dict[str, set[str]] = defaultdict(set)
    entries = 0
    with_ipa = 0
    with_hyphenation = 0
    with_accented = 0
    with input_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            entries += 1
            facts = scout_counts(entry)
            word = str(facts["word"])
            if word:
                distinct_words.add(word)
            accented = list(facts["accented"])
            if accented:
                with_accented += 1
            for form in accented:
                accented_forms.add(form)
                if word:
                    accented_by_word[word].add(form)
            if facts["has_ipa"]:
                with_ipa += 1
            if facts["has_hyphenation"]:
                with_hyphenation += 1
            rows.extend(rows_for_entry(entry, lang=lang))
            if entries % 10000 == 0:
                print(f"  read {entries} entries", file=sys.stderr)

    reviews = reviewed_rows(output)
    overrides = {(row["word"], row["marked"]) for row in reviews}
    kept = [row for row in dedupe(rows) if (row["word"], row["marked"]) not in overrides]
    kept.extend(reviews)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        staged = Path(folder) / output.name
        write_tsv(staged, kept)
        staged.replace(output)
    homograph_count = write_homographs(homographs, kept)
    bare_forms = {row["word"] for row in kept}
    accented_rows = sum(1 for row in kept if row["marked"] != row["word"])
    return {
        "entries": entries,
        "distinct_words": len(distinct_words),
        "with_ipa": with_ipa,
        "with_hyphenation": with_hyphenation,
        "entries_with_accented_canonical": with_accented,
        "unique_accented_canonical_forms": len(accented_forms),
        "lemmas_with_2plus_accented_forms": sum(1 for forms in accented_by_word.values() if len(forms) >= 2),
        "lexicon_rows": len(kept),
        "bare_forms": len(bare_forms),
        "rows_with_tuldik": accented_rows,
        "homographs": homograph_count,
        "output_bytes": output.stat().st_size,
        "homograph_bytes": homographs.stat().st_size,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build data/lexicon/diin.tsv from Kaikki JSONL.")
    parser.add_argument("--input", type=Path, help="Local kaikki JSONL. Downloads the Tagalog dump when omitted.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--homographs", type=Path)
    parser.add_argument("--lang", default="tl", choices=("tl", "ceb"), help="Wiktextract lang_code to keep (tl or ceb).")
    parser.add_argument("--url", help="Override the download URL used when --input is omitted.")
    args = parser.parse_args()
    folder = ROOT / "data" / "lexicon"
    suffix = "-ceb" if args.lang == "ceb" else ""
    args.output = args.output or folder / f"diin{suffix}.tsv"
    args.homographs = args.homographs or folder / f"homographs{suffix}.tsv"
    source = resolve_input(args.input, args.lang, args.url)
    stats = build(source, args.output, args.homographs, args.lang)
    print(f"input: {source}")
    for key, value in stats.items():
        print(f"{key}: {value}")
    print(f"wrote {args.output}")
    print(f"wrote {args.homographs}")


if __name__ == "__main__":
    main()
