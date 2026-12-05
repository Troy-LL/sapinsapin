import io
import json
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from speechbrain.inference.speaker import EncoderClassifier

XVECTOR_MODEL = "speechbrain/spkrec-xvect-voxceleb"
FSC_ROWS = "https://datasets-server.huggingface.co/rows?dataset=sapinsapin/filipinospeechcorpus&config=default&split=test"

META_NAME = "xvector_meta.json"


def _encoder(cache: Path) -> EncoderClassifier:
    return EncoderClassifier.from_hparams(
        source=XVECTOR_MODEL,
        savedir=str(cache / "spkrec-xvect"),
        run_opts={"device": "cpu"},
    )


def _embed(encoder: EncoderClassifier, audio: np.ndarray) -> np.ndarray:
    wav = torch.tensor(audio, dtype=torch.float32).unsqueeze(0)
    emb = encoder.encode_batch(wav)
    return torch.nn.functional.normalize(emb, dim=2).squeeze().numpy().astype(np.float32)


def build_mean(cache: Path, clips: int = 16) -> np.ndarray:
    encoder = _encoder(cache)
    embeddings = []
    for offset in range(0, 3000, 100):
        url = f"{FSC_ROWS}&offset={offset}&length=100"
        rows = json.load(urllib.request.urlopen(url, timeout=60))["rows"]
        for row in (r["row"] for r in rows):
            if row["speech_type"] == "read" and 1.5 <= row["duration"] <= 10 and row["num_words"] >= 3:
                audio, _ = sf.read(io.BytesIO(urllib.request.urlopen(row["audio"][0]["src"], timeout=60).read()))
                embeddings.append(_embed(encoder, audio))
                if len(embeddings) == clips:
                    return torch.stack([torch.tensor(e) for e in embeddings]).mean(0).numpy().astype(np.float32)
    raise RuntimeError(f"found only {len(embeddings)} FSC read clips for mean x-vector")


def build_single(cache: Path) -> tuple[np.ndarray, dict]:
    """One FSC read-speech clip (long sentence) instead of averaging many speakers."""
    encoder = _encoder(cache)
    best = None
    for offset in range(0, 25000, 200):
        url = f"{FSC_ROWS}&offset={offset}&length=100"
        rows = json.load(urllib.request.urlopen(url, timeout=60))["rows"]
        for row in (r["row"] for r in rows):
            if row["speech_type"] != "read" or row["duration"] < 4.5 or row["num_words"] < 6:
                continue
            candidate = (row["duration"], row)
            if best is None or candidate[0] > best[0]:
                best = candidate
    if best is None:
        raise RuntimeError("no suitable FSC read clip for single-speaker x-vector")
    row = best[1]
    audio, _ = sf.read(io.BytesIO(urllib.request.urlopen(row["audio"][0]["src"], timeout=60).read()))
    meta = {
        "mode": "single",
        "speaker_id": row["speaker_id"],
        "source_sentence": row["sentence"],
        "duration_s": row["duration"],
    }
    return _embed(encoder, audio), meta


def load_xvector(cache: Path, mode: str = "single") -> tuple[torch.Tensor, dict]:
    cache.mkdir(parents=True, exist_ok=True)
    meta_path = cache / META_NAME
    if mode == "mean":
        path = cache / "fsc_mean_xvector.npy"
        if not path.exists():
            np.save(path, build_mean(cache))
        meta = {"mode": "mean", "path": str(path.name)}
    else:
        path = cache / "fsc_single_xvector.npy"
        if not path.exists():
            vec, meta = build_single(cache)
            np.save(path, vec)
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        elif meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        else:
            meta = {"mode": "single", "path": str(path.name)}
    return torch.tensor(np.load(path), dtype=torch.float32).unsqueeze(0), meta