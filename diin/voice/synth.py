from dataclasses import dataclass

import numpy as np
import torch
from scipy.signal import butter, sosfiltfilt
from transformers import SpeechT5ForTextToSpeech, SpeechT5HifiGan, SpeechT5Tokenizer

from diin.voice.config import VoiceSettings, load_voice_settings
from diin.voice.xvector import load_speaker_for_settings

SAMPLE_RATE = 16000


@dataclass
class Engine:
    tokenizer: SpeechT5Tokenizer
    model: SpeechT5ForTextToSpeech
    vocoder: SpeechT5HifiGan


_models: dict[tuple[str, str], Engine] = {}


def get_engine(cache_dir, settings: VoiceSettings | None = None) -> Engine:
    from pathlib import Path
    settings = settings or load_voice_settings()
    key = (settings.tts_repo, settings.vocoder_repo)
    if key not in _models:
        tokenizer = SpeechT5Tokenizer.from_pretrained(settings.tts_repo)
        model = SpeechT5ForTextToSpeech.from_pretrained(settings.tts_repo).eval()
        vocoder = SpeechT5HifiGan.from_pretrained(settings.vocoder_repo).eval()
        _models[key] = Engine(tokenizer, model, vocoder)
    return _models[key]


def trim_edges(wav: np.ndarray, settings: VoiceSettings) -> np.ndarray:
    n = max(1, SAMPLE_RATE // 50)
    usable = wav.size - wav.size % n
    if usable < n * 2:
        return wav
    frames = wav[:usable].reshape(-1, n).astype(np.float32)
    rms = np.sqrt((frames * frames).mean(axis=1))
    peak = float(rms.max())
    if peak <= 0.0:
        return wav[:0]
    voiced = np.nonzero(rms > peak * settings.trim_threshold)[0]
    if voiced.size == 0:
        return wav
    pre = max(1, int(SAMPLE_RATE * settings.trim_keep_ms / 1000) // n)
    lo = max(0, int(voiced[0]) - pre) * n
    if settings.trim_leading_only:
        return wav[lo:]
    post = max(1, int(SAMPLE_RATE * settings.trim_tail_ms / 1000) // n)
    hi = min(wav.size, (int(voiced[-1]) + 1 + post) * n)
    return wav[lo:hi]


def _highpass(wav: np.ndarray, hz: float) -> np.ndarray:
    if hz <= 0 or wav.size < 64:
        return wav
    sos = butter(2, hz, btype="high", fs=SAMPLE_RATE, output="sos")
    return sosfiltfilt(sos, wav.astype(np.float64)).astype(np.float32)


def _fade(wav: np.ndarray, settings: VoiceSettings) -> np.ndarray:
    n = int(SAMPLE_RATE * settings.fade_ms / 1000)
    if wav.size < n * 4:
        return wav
    out = wav.copy()
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


def postprocess(wav: np.ndarray, settings: VoiceSettings, *, raw: bool = False) -> np.ndarray:
    if raw:
        return np.asarray(wav, dtype=np.float32)
    x = trim_edges(np.asarray(wav, dtype=np.float32), settings)
    if x.size == 0:
        return x
    x = _highpass(x, settings.highpass_hz)
    x = _fade(x, settings)
    pad = int(SAMPLE_RATE * settings.tail_pad_ms / 1000)
    x = np.concatenate([x, np.zeros(pad, dtype=np.float32)])
    peak = float(np.max(np.abs(x)))
    if peak > settings.peak_limit:
        x = x * (settings.peak_limit / peak)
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
    text: str,
    *,
    cache_dir,
    settings: VoiceSettings | None = None,
    raw_post: bool = False,
) -> tuple[np.ndarray, VoiceSettings, dict]:
    from pathlib import Path
    settings = settings or load_voice_settings()
    cache = Path(cache_dir)
    engine = get_engine(cache, settings)
    speaker, spk_meta = load_speaker_for_settings(
        cache, settings.active_speaker, settings.speakers,
    )
    ids = engine.tokenizer(text, return_tensors="pt")["input_ids"]
    if engine.tokenizer.unk_token_id in ids:
        raise ValueError(f"tokenizer dropped characters in {text!r}; use respelling, not tuldik")
    with torch.no_grad():
        wav = engine.model.generate_speech(
            ids,
            speaker,
            vocoder=engine.vocoder,
            maxlenratio=settings.maxlenratio,
            threshold=settings.threshold,
        ).numpy()
    out = postprocess(wav, settings, raw=raw_post)
    return out, settings, spk_meta