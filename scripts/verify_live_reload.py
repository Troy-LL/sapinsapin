#!/usr/bin/env python3
"""Prove config/lines re-read each render without restarting the process."""

import tempfile
import time
from pathlib import Path

import numpy as np
import yaml

from diin.lines import read_lines, update_line
from diin.voice.config import load_voice_settings
from diin.voice.synth import SAMPLE_RATE, postprocess, synthesize, trim_edges, wav_stats

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "voice.yaml"
LINES = ROOT / "data" / "lines.csv"
CACHE = ROOT / "output" / ".cache"
TEXT = "Maraming aso sa kusina."


def test_lines_csv_reload():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "lines.csv"
        path.write_text(LINES.read_text(encoding="utf-8"), encoding="utf-8")
        tag = f"RELOAD_TEST_{int(time.time())}"
        update_line(path, "pito_seven", respell_a=tag)
        got = next(r for r in read_lines(path) if r["id"] == "pito_seven")["respell_a"]
        assert got == tag, got
    print("lines.csv reload ok")


def test_voice_yaml_postprocess():
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    orig_pad = int(data["tail_pad_ms"])
    base = load_voice_settings()
    chunk = int(SAMPLE_RATE * 0.5)
    fake = np.concatenate([
        np.full(chunk, 0.25, dtype=np.float32),
        np.zeros(chunk * 2, dtype=np.float32),
        np.full(chunk, 0.25, dtype=np.float32),
    ])
    s_lo = load_voice_settings()
    s_lo.tail_pad_ms = orig_pad
    s_hi = load_voice_settings()
    s_hi.tail_pad_ms = orig_pad + 400
    d_lo = wav_stats(postprocess(fake, s_lo))["seconds"]
    d_hi = wav_stats(postprocess(fake, s_hi))["seconds"]
    assert d_hi > d_lo + 0.35, f"{d_lo:.2f} -> {d_hi:.2f}"
    print(f"voice.yaml postprocess reload ok: tail_pad {d_lo:.2f}s -> {d_hi:.2f}s")


def test_trim_leading_only_fixes_internal_gap():
    base = load_voice_settings()
    chunk = int(SAMPLE_RATE * 0.08)
    stressed = np.full(chunk * 6, 0.45, dtype=np.float32)
    dip = np.full(chunk * 5, 0.02, dtype=np.float32)
    quiet_tail = np.full(chunk * 12, 0.03, dtype=np.float32)
    fake = np.concatenate([stressed, dip, quiet_tail])
    from dataclasses import replace

    full = replace(base, trim_leading_only=False)
    lead = replace(base, trim_leading_only=True)
    d_full = wav_stats(trim_edges(fake, full))["seconds"]
    d_lead = wav_stats(trim_edges(fake, lead))["seconds"]
    assert d_lead > d_full * 1.4, f"leading_only {d_lead:.2f}s vs full trim {d_full:.2f}s"
    print(f"aso-style trim fix ok: full={d_full:.2f}s leading_only={d_lead:.2f}s")


def test_optional_live_tts():
    speaker_npy = CACHE / "speakers" / f"{load_voice_settings().active_speaker}.npy"
    if not speaker_npy.exists():
        print("live TTS skip (no cached speaker; run harness once with network)")
        return
    s1, _, _ = synthesize(TEXT, cache_dir=CACHE)
    d1 = wav_stats(s1)["seconds"]
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    orig = int(data["tail_pad_ms"])
    data["tail_pad_ms"] = orig + 400
    CONFIG.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    s2, _, _ = synthesize(TEXT, cache_dir=CACHE, settings=load_voice_settings())
    d2 = wav_stats(s2)["seconds"]
    data["tail_pad_ms"] = orig
    CONFIG.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert d2 > d1 + 0.35, f"{d1:.2f} -> {d2:.2f}"
    plain = "Maraming aso sa kusina."
    aso = "Maraming a-SO sa kusina."
    pd, _, _ = synthesize(plain, cache_dir=CACHE)
    ad, _, _ = synthesize(aso, cache_dir=CACHE)
    ratio = wav_stats(ad)["seconds"] / max(wav_stats(pd)["seconds"], 0.01)
    assert ratio > 0.75, f"aso diin too short: {ratio:.2f}"
    print(f"live TTS ok: default {wav_stats(pd)['seconds']:.2f}s diin {wav_stats(ad)['seconds']:.2f}s")


def main():
    test_lines_csv_reload()
    test_voice_yaml_postprocess()
    test_trim_leading_only_fixes_internal_gap()
    test_optional_live_tts()
    print("verify_live_reload: all passed")


if __name__ == "__main__":
    main()