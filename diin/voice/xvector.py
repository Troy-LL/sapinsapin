import io
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from speechbrain.inference.speaker import EncoderClassifier

XVECTOR_MODEL = "speechbrain/spkrec-xvect-voxceleb"
FSC_ROWS = "https://datasets-server.huggingface.co/rows?dataset=sapinsapin/filipinospeechcorpus&config=default&split=test"
BUNDLED_SPEAKERS = Path(__file__).resolve().parents[2] / "data" / "speakers"
# Cap row scans so Play does not hammer datasets-server (429).
_AUTO_LONG_MAX_OFFSET = 25000
_AUTO_LONG_PAGE = 100
_AUTO_LONG_SCAN_STEP = 200
_FSC_SPEAKER_MAX_OFFSET = 30000
_ROW_PAUSE_S = 0.15


def _urlopen_with_retry(url: str, *, timeout: float = 60, max_retries: int = 6):
    delay = 1.0
    last: urllib.error.HTTPError | None = None
    for _ in range(max_retries):
        try:
            return urllib.request.urlopen(url, timeout=timeout)
        except urllib.error.HTTPError as err:
            last = err
            if err.code == 429:
                time.sleep(delay)
                delay = min(delay * 2, 30.0)
                continue
            raise
    assert last is not None
    raise last


def _fetch_rows(offset: int, length: int = 100) -> list:
    if offset > 0:
        time.sleep(_ROW_PAUSE_S)
    url = f"{FSC_ROWS}&offset={offset}&length={length}"
    payload = json.load(_urlopen_with_retry(url))
    return payload["rows"]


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
    src = row["audio"][0]["src"]
    data = _urlopen_with_retry(src, timeout=120).read()
    audio, _ = sf.read(io.BytesIO(data))
    return audio


def build_mean(cache: Path, clips: int = 16) -> np.ndarray:
    encoder = _encoder(cache)
    embeddings = []
    for offset in range(0, 3000, 100):
        rows = _fetch_rows(offset)
        for row in (r["row"] for r in rows):
            if row["speech_type"] == "read" and 1.5 <= row["duration"] <= 10 and row["num_words"] >= 3:
                embeddings.append(_embed(encoder, _download_clip(row)))
                if len(embeddings) == clips:
                    return torch.stack([torch.tensor(e) for e in embeddings]).mean(0).numpy().astype(np.float32)
    raise RuntimeError(f"found only {len(embeddings)} FSC read clips for mean x-vector")


def build_auto_long(cache: Path) -> tuple[np.ndarray, dict]:
    encoder = _encoder(cache)
    best = None
    for offset in range(0, _AUTO_LONG_MAX_OFFSET, _AUTO_LONG_SCAN_STEP):
        rows = _fetch_rows(offset, _AUTO_LONG_PAGE)
        for row in (r["row"] for r in rows):
            if row["speech_type"] != "read" or row["duration"] < 4.5 or row["num_words"] < 6:
                continue
            candidate = (row["duration"], row)
            if best is None or candidate[0] > best[0]:
                best = candidate
            if best and best[0] >= 6.0:
                break
        if best and best[0] >= 6.0:
            break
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
    for offset in range(0, _FSC_SPEAKER_MAX_OFFSET, 200):
        rows = _fetch_rows(offset)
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
        bundled_vec = BUNDLED_SPEAKERS / f"{speaker_key}.npy"
        bundled_meta = BUNDLED_SPEAKERS / f"{speaker_key}.json"
        if bundled_vec.exists() and bundled_meta.exists():
            np.save(fname, np.load(bundled_vec))
            meta_path.write_text(bundled_meta.read_text(encoding="utf-8"), encoding="utf-8")
        elif stype == "mean":
            vec = build_mean(cache)
            meta = {"type": "mean"}
            np.save(fname, vec)
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        elif stype == "auto_long":
            vec, meta = build_auto_long(cache)
            np.save(fname, vec)
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        elif stype == "fsc_speaker_id":
            vec, meta = build_fsc_speaker(cache, speaker_spec["speaker_id"])
            np.save(fname, vec)
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            raise ValueError(f"unknown speaker type {stype!r}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return torch.tensor(np.load(fname), dtype=torch.float32).unsqueeze(0), meta


def load_speaker_for_settings(cache: Path, active_speaker: str, speakers: dict) -> tuple[torch.Tensor, dict]:
    if active_speaker not in speakers:
        raise KeyError(f"active_speaker {active_speaker!r} not in config speakers")
    return speaker_tensor(cache, active_speaker, speakers[active_speaker])