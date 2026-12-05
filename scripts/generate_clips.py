#!/usr/bin/env python3
"""Read data/lines.csv and render Default + Diin wav files."""

import argparse
import csv
import time
from pathlib import Path

import soundfile as sf

from diin.lines import read_lines
from diin.voice.synth import SAMPLE_RATE, load_engine, synthesize, wav_stats

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "lines.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--out", type=Path, default=ROOT / "output" / "clips")
    parser.add_argument("--cache", type=Path, default=ROOT / "output" / ".cache")
    parser.add_argument("--xvector", choices=("single", "mean"), default="single",
                        help="single FSC speaker (default) or mean of 16 clips")
    parser.add_argument("--raw", action="store_true", help="skip trim/fade/limit (baseline reproduction)")
    parser.add_argument("--tts", default="sapinsapin/speecht5_tts-fsc")
    parser.add_argument("--vocoder", default="microsoft/speecht5_hifigan")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    engine = load_engine(args.cache, tts_repo=args.tts, vocoder_repo=args.vocoder, xvector_mode=args.xvector)
    rows = read_lines(args.data)
    index_path = args.out / "index.csv"
    index_rows = [["order", "id", "variant", "text", "seconds", "peak", "rms", "seconds_compute"]]

    for order, row in enumerate(rows, start=1):
        line_id = row["id"].strip()
        plain = row["plain"].strip()
        respelled = row["respelled"].strip()
        for variant, text in (("default", plain), ("diin", respelled)):
            start = time.perf_counter()
            mr = 12.0 if args.raw else None
            wav = synthesize(engine, text, raw_post=args.raw, maxlenratio=mr)
            took = time.perf_counter() - start
            stats = wav_stats(wav)
            filename = f"{line_id}__{variant}.wav"
            sf.write(args.out / filename, wav, SAMPLE_RATE)
            index_rows.append([
                str(order), line_id, variant, text,
                f"{stats['seconds']:.2f}", f"{stats['peak']:.3f}", f"{stats['rms']:.4f}", f"{took:.2f}",
            ])
            print("\t".join(index_rows[-1]), flush=True)

    with index_path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(index_rows)
    meta = args.cache / "xvector_meta.json"
    print(f"wrote {len(rows) * 2} clips to {args.out}")
    print(f"xvector mode={args.xvector} meta={meta.read_text(encoding='utf-8') if meta.exists() else '{}'}")


if __name__ == "__main__":
    main()