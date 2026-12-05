#!/usr/bin/env python3
"""Read data/lines.csv + config/voice.yaml and render Default + Diin wav files."""

import argparse
import csv
import time
from pathlib import Path

import soundfile as sf

from diin.lines import read_lines, respell_candidates
from diin.voice.config import load_voice_settings
from diin.voice.synth import SAMPLE_RATE, synthesize, wav_stats

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "lines.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--out", type=Path, default=ROOT / "output" / "clips")
    parser.add_argument("--cache", type=Path, default=ROOT / "output" / ".cache")
    parser.add_argument("--raw", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    settings = load_voice_settings()
    rows = read_lines(args.data)
    index_rows = [["order", "id", "variant", "text", "seconds", "peak", "rms", "seconds_compute"]]

    for order, row in enumerate(rows, start=1):
        line_id = row["id"].strip()
        plain = row["plain"].strip()
        cands = respell_candidates(row)
        diin_text = cands[0][1] if cands else plain
        for variant, text in (("default", plain), ("diin", diin_text)):
            start = time.perf_counter()
            wav, _, _ = synthesize(text, cache_dir=args.cache, settings=settings, raw_post=args.raw)
            took = time.perf_counter() - start
            stats = wav_stats(wav)
            filename = f"{line_id}__{variant}.wav"
            sf.write(args.out / filename, wav, SAMPLE_RATE)
            index_rows.append([
                str(order), line_id, variant, text,
                f"{stats['seconds']:.2f}", f"{stats['peak']:.3f}", f"{stats['rms']:.4f}", f"{took:.2f}",
            ])
            print("\t".join(index_rows[-1]), flush=True)

    with (args.out / "index.csv").open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(index_rows)
    print(f"wrote {len(rows) * 2} clips to {args.out}")


if __name__ == "__main__":
    main()