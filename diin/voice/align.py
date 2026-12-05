"""Monotonic phoneme durations for the acoustic model.

The first guess shares frames in proportion to phoneme weights. Later passes
re-align each utterance to the mean spectrum of each phoneme, which is a small
expectation-maximization loop and does not need a separate aligner model.
"""

from __future__ import annotations

import numpy as np

from diin.voice.tagalog_text import duration_weight


def allocate(weights: np.ndarray, n_frames: int) -> np.ndarray:
    """Positive integer durations that sum to n_frames."""
    weights = np.asarray(weights, dtype=np.float64)
    count = len(weights)
    if count == 0 or n_frames < count:
        raise ValueError("Each phoneme needs at least one mel frame.")
    raw = np.maximum(weights, 1e-6)
    raw = raw / raw.sum() * n_frames
    base = np.maximum(np.floor(raw).astype(np.int64), 1)
    guard = 0
    while int(base.sum()) > n_frames and guard < n_frames * 4:
        index = int(np.argmax(base))
        if base[index] == 1:
            break
        base[index] -= 1
        guard += 1
    if int(base.sum()) > n_frames:
        raise ValueError("Could not fit phoneme durations into the clip.")
    remainder = n_frames - int(base.sum())
    order = np.argsort(-(raw - np.floor(raw)))
    for step in range(remainder):
        base[int(order[step % count])] += 1
    if int(base.sum()) != n_frames or np.any(base < 1):
        raise ValueError("Duration allocation did not cover the clip.")
    return base.astype(np.int32)


def _durations_python(cost: np.ndarray) -> np.ndarray | None:
    """Least-cost path where every phoneme takes at least one frame."""
    phonemes, frames = cost.shape
    if frames < phonemes:
        return None
    limit = 1e30
    score = np.full((phonemes, frames), limit, dtype=np.float64)
    switch = np.zeros((phonemes, frames), dtype=np.uint8)
    score[0, 0] = cost[0, 0]
    for frame in range(1, frames - (phonemes - 1)):
        score[0, frame] = score[0, frame - 1] + cost[0, frame]
    for phone in range(1, phonemes):
        start = phone
        stop = frames - (phonemes - 1 - phone)
        score[phone, start] = score[phone - 1, start - 1] + cost[phone, start]
        switch[phone, start] = 1
        for frame in range(start + 1, stop):
            stay = score[phone, frame - 1]
            move = score[phone - 1, frame - 1]
            if move < stay:
                score[phone, frame] = move + cost[phone, frame]
                switch[phone, frame] = 1
            else:
                score[phone, frame] = stay + cost[phone, frame]
    durations = np.zeros(phonemes, dtype=np.int32)
    phone, frame = phonemes - 1, frames - 1
    while True:
        durations[phone] += 1
        if phone == 0 and frame == 0:
            break
        if phone > 0 and switch[phone, frame] == 1:
            phone -= 1
            frame -= 1
        else:
            frame -= 1
            if frame < 0:
                return None
    if int(durations.sum()) != frames or np.any(durations < 1):
        return None
    return durations


_NUMBA_DP = None


def _numba_dp():
    global _NUMBA_DP
    if _NUMBA_DP is not None:
        return _NUMBA_DP
    try:
        from numba import njit
    except ImportError:
        _NUMBA_DP = False
        return None

    @njit(cache=True)
    def dp(cost):
        phonemes, frames = cost.shape
        durations = np.zeros(phonemes, dtype=np.int32)
        if frames < phonemes:
            return durations
        score = np.full((phonemes, frames), 1e30)
        switch = np.zeros((phonemes, frames), dtype=np.uint8)
        score[0, 0] = cost[0, 0]
        for frame in range(1, frames - (phonemes - 1)):
            score[0, frame] = score[0, frame - 1] + cost[0, frame]
        for phone in range(1, phonemes):
            start = phone
            stop = frames - (phonemes - 1 - phone)
            score[phone, start] = score[phone - 1, start - 1] + cost[phone, start]
            switch[phone, start] = 1
            for frame in range(start + 1, stop):
                stay = score[phone, frame - 1]
                move = score[phone - 1, frame - 1]
                if move < stay:
                    score[phone, frame] = move + cost[phone, frame]
                    switch[phone, frame] = 1
                else:
                    score[phone, frame] = stay + cost[phone, frame]
        phone = phonemes - 1
        frame = frames - 1
        while True:
            durations[phone] += 1
            if phone == 0 and frame == 0:
                break
            if phone > 0 and switch[phone, frame] == 1:
                phone -= 1
                frame -= 1
            else:
                frame -= 1
                if frame < 0:
                    return np.zeros(phonemes, dtype=np.int32)
        return durations

    _NUMBA_DP = dp
    return dp


def monotonic_durations(cost: np.ndarray) -> np.ndarray | None:
    cost = np.ascontiguousarray(cost, dtype=np.float64)
    compiled = _numba_dp()
    if compiled is not None:
        durations = compiled(cost)
        if int(durations.sum()) != cost.shape[1] or np.any(durations < 1):
            return None
        return durations
    return _durations_python(cost)


def initial_durations(phonemes: list[str], n_frames: int) -> np.ndarray:
    weights = np.array([duration_weight(phoneme) for phoneme in phonemes], dtype=np.float64)
    return allocate(weights, n_frames)


def refine_duration(mel: np.ndarray, phonemes: list[str], means: np.ndarray,
                    ids: np.ndarray) -> np.ndarray:
    """Align one clip to phoneme mean spectra. Falls back to the proportional guess."""
    durations = initial_durations(phonemes, mel.shape[0])
    if means is None:
        return durations
    cost = np.sum((mel[:, None, :] - means[ids][None, :, :]) ** 2, axis=2).T
    # cost is (phonemes, frames)
    aligned = monotonic_durations(np.ascontiguousarray(cost))
    return durations if aligned is None else aligned
