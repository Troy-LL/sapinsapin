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


def _download_clip(row: dict) -> np.ndarray:
    audio, _ = sf.read(io.BytesIO(urllib.request.urlopen(row["audio"][0]["src"], timeout=60).read()))
    return audio


def build_mean(cache: Path, clips: int = 16) -> np.ndarray:
    encoder = _encoder(cache)
    embeddings = []
    for offset in range(0, 3000, 100):
        url = f"{FSC_ROWS}&offset={offset}&length=100"
        rows = json.load(urllib.request.urlopen(url, timeout=60))["rows"]
        for row in (r["row"] for r in rows):
            if row["speech_type"] == "read" and 1.5 <= row["duration"] <= 10 and row["num_words"] >= 3:
                embeddings.append(_embed(encoder, _download_clip(row)))
                if len(embeddings) == clips:
                    return torch.stack([torch.tensor(e) for e in embeddings]).mean(0).numpy().astype(np.float32)
    raise RuntimeError(f"found only {len(embeddings)} FSC read clips for mean x-vector")


def build_auto_long(cache: Path) -> tuple[np.ndarray, dict]:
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
        raise RuntimeError("no suitable FSC read clip for auto_long x-vector")
    row = best[1]
    meta = {
        "type": "auto_long",
        "speaker_id": row["speaker_id"],
        "source_sentence": row["sentence"],
        "duration_s": row["duration"],
    }
    return _embed(encoder, _download_clip(row)), meta


def build_fsc_speaker(cache: Path, speaker_id: str) -> tuple[np.ndarray, dict]:
    encoder = _encoder(cache)
    best = None
    for offset in range(0, 30000, 200):
        url = f"{FSC_ROWS}&offset={offset}&length=100"
        rows = json.load(urllib.request.urlopen(url, timeout=60))["rows"]
        for row in (r["row"] for r in rows):
            if row["speech_type"] != "read" or row["speaker_id"] != speaker_id:
                continue
            candidate = (row["duration"], row)
            if best is None or candidate[0] > best[0]:
                best = candidate
    if best is None:
        raise RuntimeError(f"no FSC read clip for speaker_id={speaker_id!r}")
    row = best[1]
    meta = {"type": "fsc_speaker_id", "speaker_id": speaker_id, "source_sentence": row["sentence"]}
    return _embed(encoder, _download_clip(row)), meta


def speaker_tensor(cache: Path, speaker_key: str, speaker_spec: dict) -> tuple[torch.Tensor, dict]:
    cache.mkdir(parents=True, exist_ok=True)
    speakers_dir = cache / "speakers"
    speakers_dir.mkdir(exist_ok=True)
    stype = speaker_spec["type"]
    fname = speakers_dir / f"{speaker_key}.npy"
    meta_path = speakers_dir / f"{speaker_key}.json"
    if not fname.exists():
        if stype == "mean":
            vec = build_mean(cache)
            meta = {"type": "mean"}
        elif stype == "auto_long":
            vec, meta = build_auto_long(cache)
        elif stype == "fsc_speaker_id":
            vec, meta = build_fsc_speaker(cache, speaker_spec["speaker_id"])
        else:
            raise ValueError(f"unknown speaker type {stype!r}")
        np.save(fname, vec)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return torch.tensor(np.load(fname), dtype=torch.float32).unsqueeze(0), meta


def load_speaker_for_settings(cache: Path, active_speaker: str, speakers: dict) -> tuple[torch.Tensor, dict]:
    if active_speaker not in speakers:
        raise KeyError(f"active_speaker {active_speaker!r} not in config speakers")
    return speaker_tensor(cache, active_speaker, speakers[active_speaker])