"""Resample 16 kHz synthesis to the 24 kHz PCM16 contract."""

from __future__ import annotations

import numpy as np

MODEL_RATE = 16_000
WAV_RATE = 24_000


def resample_16k_to_24k(wav: np.ndarray) -> np.ndarray:
    """Linear resample. 16 kHz to 24 kHz is 3/2, and speech formants sit below 8 kHz."""
    wav = np.asarray(wav, dtype=np.float64)
    if wav.ndim != 1 or len(wav) == 0:
        return wav.astype(np.float32)
    n_out = int(round(len(wav) * WAV_RATE / MODEL_RATE))
    if n_out <= 1:
        return np.zeros(max(n_out, 0), dtype=np.float32)
    source = np.linspace(0.0, 1.0, len(wav), endpoint=False)
    target = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.interp(target, source, wav).astype(np.float32)
