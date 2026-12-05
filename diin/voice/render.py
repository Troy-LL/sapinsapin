from dataclasses import replace
from pathlib import Path

import numpy as np

from diin.voice.config import VoiceSettings, load_voice_settings, settings_snapshot
from diin.voice.hosted import HostedTtsError, api_key_configured, synthesize_hosted
from diin.voice.speak import stress_comma_after_first_word
from diin.voice.synth import SAMPLE_RATE, synthesize, wav_stats

RenderResult = tuple[np.ndarray, int, str, str | None]


def with_overrides(
    settings: VoiceSettings | None,
    *,
    speaker_key: str | None = None,
    backend: str | None = None,
    hosted_voice: str | None = None,
) -> VoiceSettings:
    base = settings or load_voice_settings()
    kwargs: dict = {}
    if speaker_key:
        kwargs["active_speaker"] = speaker_key
    if backend:
        kwargs["backend"] = backend
    if hosted_voice:
        kwargs["hosted_voice"] = hosted_voice
    return replace(base, **kwargs) if kwargs else base


def render_clip(
    text: str,
    *,
    cache_dir: Path,
    settings: VoiceSettings | None = None,
    speaker_key: str | None = None,
    backend: str | None = None,
    hosted_voice: str | None = None,
    raw_post: bool = False,
) -> RenderResult:
    cfg = with_overrides(settings, speaker_key=speaker_key, backend=backend, hosted_voice=hosted_voice)
    snap = settings_snapshot(cfg)
    cleaned = (text or "").strip()
    if not cleaned:
        raise HostedTtsError("Input text is empty.")

    if cfg.backend == "hosted":
        if not api_key_configured():
            raise HostedTtsError("Hosted backend unavailable: set SAPIN_API_KEY on the server.")
        wav, sr = synthesize_hosted(
            cleaned,
            voice=cfg.hosted_voice,
            model=cfg.hosted_model,
            api_base=cfg.hosted_api_base,
        )
        stats = f"{wav_stats(wav)['seconds']:.2f}s @ {sr} Hz (hosted Orpheus)"
        return wav, sr, snap, stats

    spoken = cleaned
    if cfg.stress_comma_pause and cfg.backend != "hosted":
        spoken = stress_comma_after_first_word(cleaned)
    wav, _, _ = synthesize(spoken, cache_dir=cache_dir, settings=cfg, raw_post=raw_post)
    st = wav_stats(wav)
    return wav, SAMPLE_RATE, snap, f"{st['seconds']:.2f}s peak {st['peak']:.3f} (local SpeechT5)"


def audio_for_gradio(result: RenderResult) -> tuple[int, np.ndarray]:
    wav, sr, _, _ = result
    return sr, wav