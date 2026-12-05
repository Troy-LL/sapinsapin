"""16 kHz log-mel features and a Griffin-Lim inverter.

The filter bank matches the SpeechT5 recipe (Slaney mel, 80 bins, 80–7600 Hz,
1024-point Hann, hop 256, amplitude spectrum, log10) so a SpeechT5 HiFi-GAN
can sit on the same features. Griffin-Lim does not need that vocoder.
"""

from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16_000
N_FFT = 1024
HOP = 256
N_MEL = 80
FMIN = 80.0
FMAX = 7600.0
MEL_FLOOR = 1e-10


def _hertz_to_mel(freq: np.ndarray) -> np.ndarray:
    min_log_hertz = 1000.0
    min_log_mel = 15.0
    logstep = 27.0 / np.log(6.4)
    mels = 3.0 * freq / 200.0
    log_region = freq >= min_log_hertz
    mels = np.asarray(mels, dtype=np.float64).copy()
    mels[log_region] = min_log_mel + np.log(freq[log_region] / min_log_hertz) * logstep
    return mels


def _mel_to_hertz(mels: np.ndarray) -> np.ndarray:
    min_log_hertz = 1000.0
    min_log_mel = 15.0
    logstep = np.log(6.4) / 27.0
    freq = 200.0 * mels / 3.0
    freq = np.asarray(freq, dtype=np.float64).copy()
    log_region = mels >= min_log_mel
    freq[log_region] = min_log_hertz * np.exp(logstep * (mels[log_region] - min_log_mel))
    return freq


def mel_filter_bank() -> np.ndarray:
    """Shape (n_freq, n_mel), Slaney-normalized."""
    n_freq = N_FFT // 2 + 1
    mel_min = _hertz_to_mel(np.array([FMIN]))[0]
    mel_max = _hertz_to_mel(np.array([FMAX]))[0]
    mel_freqs = np.linspace(mel_min, mel_max, N_MEL + 2)
    filter_freqs = _mel_to_hertz(mel_freqs)
    fft_freqs = np.linspace(0, SAMPLE_RATE // 2, n_freq)
    slopes = filter_freqs[np.newaxis, :] - fft_freqs[:, np.newaxis]
    difference = np.diff(filter_freqs)
    down = -slopes[:, :-2] / difference[:-1]
    up = slopes[:, 2:] / difference[1:]
    weights = np.maximum(0.0, np.minimum(down, up))
    enorm = 2.0 / (filter_freqs[2:N_MEL + 2] - filter_freqs[:N_MEL])
    return (weights * enorm).astype(np.float64)


def hann_window() -> np.ndarray:
    # Periodic Hann: numpy hanning(n + 1)[:-1].
    window = np.hanning(N_FFT + 1).astype(np.float64)
    return window[:-1]


_FILTERS = None
_WINDOW = None


def filters() -> np.ndarray:
    global _FILTERS
    if _FILTERS is None:
        _FILTERS = mel_filter_bank()
    return _FILTERS


def window() -> np.ndarray:
    global _WINDOW
    if _WINDOW is None:
        _WINDOW = hann_window()
    return _WINDOW


def _stft(wav: np.ndarray) -> np.ndarray:
    """Complex STFT, shape (n_freq, frames), center-padded like SpeechT5."""
    wav = np.asarray(wav, dtype=np.float64)
    pad = N_FFT // 2
    padded = np.pad(wav, (pad, pad), mode="reflect") if len(wav) else wav
    if len(padded) < N_FFT:
        padded = np.pad(padded, (0, N_FFT - len(padded)))
    n_frames = 1 + (len(padded) - N_FFT) // HOP
    frames = np.lib.stride_tricks.as_strided(
        padded,
        shape=(n_frames, N_FFT),
        strides=(padded.strides[0] * HOP, padded.strides[0]),
        writeable=False,
    )
    return np.fft.rfft(frames * window(), n=N_FFT).T


def log_mel(wav: np.ndarray) -> np.ndarray:
    """Log10 mel spectrogram, shape (frames, 80), from a mono float waveform."""
    if np.asarray(wav).ndim != 1:
        raise ValueError("log_mel expects one channel")
    magnitude = np.abs(_stft(wav))
    mel = np.maximum(MEL_FLOOR, filters().T @ magnitude)
    return np.log10(mel).T.astype(np.float32)


def _istft(spectrogram: np.ndarray, length: int | None = None) -> np.ndarray:
    """Invert a complex spectrogram of shape (n_freq, frames)."""
    frames = np.fft.irfft(spectrogram.T, n=N_FFT)
    win = window()
    n_frames = frames.shape[0]
    size = N_FFT + HOP * (n_frames - 1)
    output = np.zeros(size, dtype=np.float64)
    weights = np.zeros(size, dtype=np.float64)
    for index in range(n_frames):
        start = index * HOP
        output[start:start + N_FFT] += frames[index] * win
        weights[start:start + N_FFT] += win ** 2
    safe = weights > 1e-8
    output[safe] /= weights[safe]
    pad = N_FFT // 2
    body = output[pad:len(output) - pad]
    if length is not None:
        body = body[:length]
    return body


def griffin_lim(mel: np.ndarray, *, iterations: int = 24, seed: int = 0) -> np.ndarray:
    """Waveform at 16 kHz from a (frames, 80) log10 mel spectrogram."""
    mel = np.asarray(mel, dtype=np.float64)
    linear = np.maximum(10.0 ** mel, MEL_FLOOR)
    basis = filters().T
    magnitude = np.maximum(np.linalg.pinv(basis) @ linear.T, 0.0)
    rng = np.random.default_rng(seed)
    angles = np.exp(2j * np.pi * rng.random(magnitude.shape))
    for _ in range(iterations):
        waveform = _istft(magnitude * angles, length=None)
        rebuilt = _stft(waveform)
        frames = min(rebuilt.shape[1], magnitude.shape[1])
        angles = np.exp(1j * np.angle(rebuilt[:, :frames]))
        if frames < magnitude.shape[1]:
            angles = np.concatenate(
                [angles, np.exp(2j * np.pi * rng.random((magnitude.shape[0], magnitude.shape[1] - frames)))],
                axis=1,
            )
    waveform = _istft(magnitude * angles)
    peak = np.max(np.abs(waveform)) if len(waveform) else 1.0
    if peak > 1:
        waveform = waveform / peak
    return waveform.astype(np.float32)
