"""CPU ONNX voice for the Grokbot relay. No network and no API key."""

from __future__ import annotations

import io
import json
import re
import threading
import wave
from pathlib import Path

import numpy as np

from diin.pcm import SAMPLE_RATE, pcm_frames
from diin.voice.melspec import griffin_lim
from diin.voice.resample import resample_16k_to_24k
from diin.voice.tagalog_text import PHONEMES, phoneme_ids

VOICE_DIR = Path(__file__).resolve().parents[2] / "voices" / "grokbot-tl"
_MAX_PHONEMES = 280
_MAX_FRAMES = 1800
_LOCK = threading.Lock()
_CACHE: dict[str, "LocalVoice"] = {}


class LocalVoiceError(RuntimeError):
    """The local voice could not load or render. No partial audio is returned."""


def onnx_parameter_count(path: Path) -> int:
    """Number of stored initializer elements. This is the weight count, not the file size."""
    import onnx

    model = onnx.load(str(path))
    total = 0
    for initializer in model.graph.initializer:
        count = 1
        for dim in initializer.dims:
            count *= int(dim)
        total += count
    return total


def _pcm16_wav(samples: np.ndarray, rate: int = SAMPLE_RATE) -> bytes:
    pcm = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    frames = (pcm * 32767.0).astype("<i2")
    if len(frames) == 0:
        raise LocalVoiceError("Local voice produced empty audio.")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(frames.tobytes())
    wav = buffer.getvalue()
    try:
        pcm_frames(wav)
    except ValueError as exc:
        raise LocalVoiceError(str(exc)) from exc
    return wav


def _chunks(text: str):
    text = text.strip()
    sentences = [part.strip() for part in re.findall(r".+?[.!?]+(?:\s+|$)|.+$", text, flags=re.S)]
    sentences = [part for part in sentences if part]
    if not sentences:
        raise LocalVoiceError("Local voice needs nonempty text.")
    packed: list[str] = []
    current = ""
    for sentence in sentences:
        if current and len(current) + 1 + len(sentence) > 360:
            packed.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        packed.append(current)
    return packed


class LocalVoice:
    """One loaded ONNX voice. speak() returns a 24 kHz mono PCM16 WAV."""

    def __init__(self, voice_dir: Path | None = None):
        import onnxruntime as ort

        self.dir = Path(voice_dir or VOICE_DIR)
        config_path = self.dir / "config.json"
        if not config_path.is_file():
            raise LocalVoiceError(
                "Local voice files are not installed. Train or export voices/grokbot-tl first."
            )
        self.config = json.loads(config_path.read_text(encoding="utf-8"))
        if list(self.config.get("phonemes", [])) != list(PHONEMES):
            raise LocalVoiceError("Local voice phoneme table does not match this checkout.")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 0
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        providers = ["CPUExecutionProvider"]
        try:
            self.encoder = ort.InferenceSession(
                str(self.dir / "encoder.onnx"), options, providers=providers)
            self.decoder = ort.InferenceSession(
                str(self.dir / "decoder.onnx"), options, providers=providers)
        except (OSError, ort.OrtException) as exc:
            raise LocalVoiceError("Local voice ONNX graphs could not be loaded on CPU.") from exc
        vocoder = self.dir / "vocoder.onnx"
        self.vocoder = None
        if vocoder.is_file():
            self.vocoder = ort.InferenceSession(str(vocoder), options, providers=providers)
        self.length_scale = float(self.config.get("length_scale", 1.0))

    def _mel(self, text: str) -> np.ndarray:
        ids = np.asarray(phoneme_ids(text), dtype=np.int64)[None, :]
        hidden, log_duration = self.encoder.run(None, {"ids": ids})
        log_duration = np.clip(log_duration[0], -0.2, 3.5)
        durations = np.maximum(
            1, np.rint(np.exp(log_duration) * self.length_scale)
        ).astype(np.int64)
        durations = np.clip(durations, 1, 36)
        total = int(durations.sum())
        if total > _MAX_FRAMES:
            durations = np.maximum(1, np.floor(durations * _MAX_FRAMES / total)).astype(np.int64)
        expanded = np.repeat(hidden[0], durations, axis=0)[None, :, :].astype(np.float32)
        mel = self.decoder.run(None, {"hidden": expanded})[0]
        return mel[0]

    def _waveform(self, text: str) -> np.ndarray:
        pieces = []
        for chunk in _chunks(text):
            ids = phoneme_ids(chunk)
            if len(ids) > _MAX_PHONEMES:
                # A single sentence can still be long. The duration cap keeps the mel finite.
                pass
            mel = self._mel(chunk)
            if self.vocoder is not None:
                wave16 = self.vocoder.run(None, {"spectrogram": mel[None, :, :]})[0]
                wave16 = np.asarray(wave16, dtype=np.float32).reshape(-1)
            else:
                wave16 = griffin_lim(mel)
            audio = resample_16k_to_24k(wave16)
            fade = min(120, max(0, len(audio) // 8))
            if fade:
                ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
                audio[:fade] *= ramp
                audio[-fade:] *= ramp[::-1]
            pieces.append(audio)
            pieces.append(np.zeros(int(0.04 * SAMPLE_RATE), dtype=np.float32))
        if pieces:
            pieces.pop()
        audio = np.concatenate(pieces) if pieces else np.zeros(1, dtype=np.float32)
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak > 1e-4:
            audio = audio / peak * 0.9
        return audio

    def speak(self, text: str) -> bytes:
        if not isinstance(text, str) or not text.strip():
            raise LocalVoiceError("Local voice needs nonempty text.")
        try:
            return _pcm16_wav(self._waveform(text))
        except LocalVoiceError:
            raise
        except Exception as exc:
            raise LocalVoiceError("Local voice failed while rendering.") from exc


def load_voice(voice_dir: Path | None = None) -> LocalVoice:
    path = str(Path(voice_dir or VOICE_DIR).resolve())
    with _LOCK:
        voice = _CACHE.get(path)
        if voice is None:
            voice = LocalVoice(Path(path))
            _CACHE[path] = voice
        return voice


def clear_voice_cache() -> None:
    with _LOCK:
        _CACHE.clear()
