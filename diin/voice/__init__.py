"""Legacy exports remain available without loading SpeechT5 for hosted clients."""

from importlib import import_module

_EXPORTS = {
    "SAMPLE_RATE": "synth", "synthesize": "synth", "wav_stats": "synth",
    "HostedTtsError": "hosted", "api_key_configured": "hosted",
    "load_voice_settings": "config", "settings_snapshot": "config", "render_clip": "render",
}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(name)
    return getattr(import_module(f".{_EXPORTS[name]}", __name__), name)
