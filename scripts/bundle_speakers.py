#!/usr/bin/env python3
"""Download FSC reference clips once and write data/speakers/*.npy for offline Play.

Usage:
    PYTHONPATH=. python scripts/bundle_speakers.py
    PYTHONPATH=. python scripts/bundle_speakers.py --keys spk_42 long_read
"""

from __future__ import annotations

import argparse
import io
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from speechbrain.inference.speaker import EncoderClassifier

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "data" / "speakers"
REFS = BUNDLE / "refs"
CACHE = ROOT / "output" / ".cache"
FSC_ROWS = (
    "https://datasets-server.huggingface.co/rows"
    "?dataset=sapinsapin/filipinospeechcorpus&config=default&split=test"
)
XVECTOR_MODEL = "speechbrain/spkrec-xvect-voxceleb"

SPEAKER_IDS = {
    "spk_42": "42",
    "spk_35": "35",
    "spk_50": "50",
}


def _fetch(offset: int, length: int = 100) -> list:
    time.sleep(0.4)
    url = f"{FSC_ROWS}&offset={offset}&length={length}"
    return json.load(urllib.request.urlopen(url, timeout=90))["rows"]


def find_fsc_clip(*, speaker_id: str | None = None, min_duration: float = 1.0,
                  min_words: int = 0, max_offset: int = 12000) -> dict:
    best = None
    for offset in range(0, max_offset, 400):
        for row in (r["row"] for r in _fetch(offset)):
            if row.get("speech_type") != "read" or row["duration"] < min_duration:
                continue
            if min_words and row.get("num_words", 0) < min_words:
                continue
            if speaker_id is not None and row.get("speaker_id") != speaker_id:
                continue
            if best is None or row["duration"] > best["duration"]:
                best = row
        if best and speaker_id and best["duration"] >= max(min_duration, 3.0):
            break
        if best and speaker_id is None and best["duration"] >= 6.0:
            break
    if best is None:
        raise RuntimeError(f"no FSC clip speaker_id={speaker_id!r} min_duration={min_duration}")
    return best


def embed_from_wav(encoder: EncoderClassifier, path: Path) -> np.ndarray:
    audio, _ = sf.read(path)
    wav = torch.tensor(audio, dtype=torch.float32).unsqueeze(0)
    emb = encoder.encode_batch(wav)
    return torch.nn.functional.normalize(emb, dim=2).squeeze().numpy().astype(np.float32)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keys", nargs="*", default=list(SPEAKER_IDS.keys()) + ["long_read"])
    args = parser.parse_args()
    REFS.mkdir(parents=True, exist_ok=True)
    BUNDLE.mkdir(parents=True, exist_ok=True)
    encoder = EncoderClassifier.from_hparams(
        source=XVECTOR_MODEL,
        savedir=str(CACHE / "spkrec-xvect"),
        run_opts={"device": "cpu"},
    )

    for key in args.keys:
        npy = BUNDLE / f"{key}.npy"
        meta_json = BUNDLE / f"{key}.json"
        if npy.exists() and meta_json.exists():
            print(f"skip {key} (already bundled)")
            continue

        wav_path = REFS / f"{key}.wav"
        if key == "long_read":
            row = find_fsc_clip(min_duration=4.5, min_words=6, max_offset=25000)
            meta = {
                "type": "auto_long",
                "speaker_id": row["speaker_id"],
                "source_sentence": row["sentence"],
                "duration_s": row["duration"],
            }
        elif key in SPEAKER_IDS:
            row = find_fsc_clip(speaker_id=SPEAKER_IDS[key], min_duration=1.5)
            meta = {
                "type": "fsc_speaker_id",
                "speaker_id": SPEAKER_IDS[key],
                "source_sentence": row["sentence"],
                "duration_s": row["duration"],
            }
        else:
            raise SystemExit(f"unknown key {key!r}")

        if not wav_path.exists():
            data = urllib.request.urlopen(row["audio"][0]["src"], timeout=120).read()
            wav_path.write_bytes(data)
            (REFS / f"{key}.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"downloaded {key} ({meta.get('duration_s')}s)")

        vec = embed_from_wav(encoder, wav_path)
        np.save(npy, vec)
        meta_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {npy.relative_to(ROOT)}")

    cache_speakers = CACHE / "speakers"
    cache_speakers.mkdir(parents=True, exist_ok=True)
    for key in args.keys:
        for ext in (".npy", ".json"):
            src = BUNDLE / f"{key}{ext}"
            if src.exists():
                (cache_speakers / f"{key}{ext}").write_bytes(src.read_bytes())
    print("synced output/.cache/speakers/")


if __name__ == "__main__":
    main()