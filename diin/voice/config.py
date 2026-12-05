from dataclasses import dataclass
from pathlib import Path

import yaml

from diin.voice.hosted import DEFAULT_API_BASE, DEFAULT_HOSTED_VOICES, DEFAULT_MODEL

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VOICE_CONFIG = ROOT / "config" / "voice.yaml"


@dataclass
class VoiceSettings:
    backend: str
    tts_repo: str
    vocoder_repo: str
    active_speaker: str
    speakers: dict
    hosted_api_base: str
    hosted_model: str
    hosted_voice: str
    hosted_voices: list[str]
    maxlenratio: float
    threshold: float
    trim_threshold: float
    trim_keep_ms: int
    trim_tail_ms: int
    trim_leading_only: bool
    tail_pad_ms: int
    peak_limit: float
    fade_ms: int
    highpass_hz: float
    stress_comma_pause: bool


def load_voice_settings(path: Path | None = None) -> VoiceSettings:
    path = path or DEFAULT_VOICE_CONFIG
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    hosted = data.get("hosted") or {}
    voices = hosted.get("voices") or DEFAULT_HOSTED_VOICES
    return VoiceSettings(
        backend=str(data.get("backend", "local")),
        tts_repo=data["tts_repo"],
        vocoder_repo=data["vocoder_repo"],
        active_speaker=data["active_speaker"],
        speakers=data["speakers"],
        hosted_api_base=str(hosted.get("api_base", DEFAULT_API_BASE)),
        hosted_model=str(hosted.get("model", DEFAULT_MODEL)),
        hosted_voice=str(hosted.get("voice", voices[0] if voices else "FIL_0084")),
        hosted_voices=[str(v) for v in voices],
        maxlenratio=float(data.get("maxlenratio", 20.0)),
        threshold=float(data.get("threshold", 0.5)),
        trim_threshold=float(data.get("trim_threshold", 0.08)),
        trim_keep_ms=int(data.get("trim_keep_ms", 30)),
        trim_tail_ms=int(data.get("trim_tail_ms", 120)),
        trim_leading_only=bool(data.get("trim_leading_only", True)),
        tail_pad_ms=int(data.get("tail_pad_ms", 180)),
        peak_limit=float(data.get("peak_limit", 0.92)),
        fade_ms=int(data.get("fade_ms", 15)),
        highpass_hz=float(data.get("highpass_hz", 0)),
        stress_comma_pause=bool(data.get("stress_comma_pause", False)),
    )


def settings_snapshot(settings: VoiceSettings) -> str:
    import json

    payload = {
        "backend": settings.backend,
        "hosted_voice": settings.hosted_voice,
        "hosted_model": settings.hosted_model,
        "active_speaker": settings.active_speaker,
        "maxlenratio": settings.maxlenratio,
        "threshold": settings.threshold,
        "trim_leading_only": settings.trim_leading_only,
        "trim_threshold": settings.trim_threshold,
        "tail_pad_ms": settings.tail_pad_ms,
        "peak_limit": settings.peak_limit,
    }
    return json.dumps(payload, sort_keys=True)