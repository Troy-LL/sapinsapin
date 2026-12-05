from dataclasses import dataclass

import numpy as np
import torch
from transformers import SpeechT5ForTextToSpeech, SpeechT5HifiGan, SpeechT5Tokenizer

from diin.voice.xvector import load_xvector

SAMPLE_RATE = 16000
TTS_REPO = "sapinsapin/speecht5_tts-fsc"
VOCODER_REPO = "microsoft/speecht5_hifigan"
# halohalo serving default; stop token is unreliable on these checkpoints.
MAXLENRATIO = 20.0
TRIM_THRESHOLD = 0.08
TRIM_KEEP_MS = 30
TRIM_TAIL_MS = 120
TAIL_PAD_MS = 180
PEAK_LIMIT = 0.92
FADE_MS = 15


@dataclass
class Engine:
    tokenizer: SpeechT5Tokenizer
    model: SpeechT5ForTextToSpeech
    vocoder: SpeechT5HifiGan
    speaker: torch.Tensor
    xvector_meta: dict


def load_engine(cache_dir, tts_repo: str = TTS_REPO, vocoder_repo: str = VOCODER_REPO,
                xvector_mode: str = "single") -> Engine:
    from pathlib import Path
    cache = Path(cache_dir)
    speaker, meta = load_xvector(cache, mode=xvector_mode)
    tokenizer = SpeechT5Tokenizer.from_pretrained(tts_repo)
    model = SpeechT5ForTextToSpeech.from_pretrained(tts_repo).eval()
    vocoder = SpeechT5HifiGan.from_pretrained(vocoder_repo).eval()
    return Engine(tokenizer, model, vocoder, speaker, meta)


def trim_edges(wav: np.ndarray) -> np.ndarray:
    n = max(1, SAMPLE_RATE // 50)
    usable = wav.size - wav.size % n
    if usable < n * 2:
        return wav
    frames = wav[:usable].reshape(-1, n).astype(np.float32)
    rms = np.sqrt((frames * frames).mean(axis=1))
    peak = float(rms.max())
    if peak <= 0.0:
        return wav[:0]
    voiced = np.nonzero(rms > peak * TRIM_THRESHOLD)[0]
    if voiced.size == 0:
        return wav
    pre = max(1, int(SAMPLE_RATE * TRIM_KEEP_MS / 1000) // n)
    post = max(1, int(SAMPLE_RATE * TRIM_TAIL_MS / 1000) // n)
    lo = max(0, int(voiced[0]) - pre) * n
    hi = min(wav.size, (int(voiced[-1]) + 1 + post) * n)
    return wav[lo:hi]


def _fade(wav: np.ndarray) -> np.ndarray:
    n = int(SAMPLE_RATE * FADE_MS / 1000)
    if wav.size < n * 4:
        return wav
    out = wav.copy()
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


def postprocess(wav: np.ndarray, *, raw: bool = False) -> np.ndarray:
    if raw:
        return np.asarray(wav, dtype=np.float32)
    x = trim_edges(np.asarray(wav, dtype=np.float32))
    if x.size == 0:
        return x
    x = _fade(x)
    pad = int(SAMPLE_RATE * TAIL_PAD_MS / 1000)
    x = np.concatenate([x, np.zeros(pad, dtype=np.float32)])
    peak = float(np.max(np.abs(x)))
    if peak > PEAK_LIMIT:
        x = x * (PEAK_LIMIT / peak)
    return x


def wav_stats(wav: np.ndarray) -> dict:
    if wav.size == 0:
        return {"seconds": 0.0, "peak": 0.0, "rms": 0.0}
    return {
        "seconds": float(len(wav) / SAMPLE_RATE),
        "peak": float(np.max(np.abs(wav))),
        "rms": float(np.sqrt(np.mean(wav * wav))),
    }


def synthesize(
    engine: Engine,
    text: str,
    *,
    raw_post: bool = False,
    maxlenratio: float | None = None,
) -> np.ndarray:
    ids = engine.tokenizer(text, return_tensors="pt")["input_ids"]
    if engine.tokenizer.unk_token_id in ids:
        raise ValueError(f"tokenizer dropped characters in {text!r}; use respelling, not tuldik")
    with torch.no_grad():
        wav = engine.model.generate_speech(
            ids,
            engine.speaker,
            vocoder=engine.vocoder,
            maxlenratio=maxlenratio if maxlenratio is not None else MAXLENRATIO,
        ).numpy()
    return postprocess(wav, raw=raw_post)