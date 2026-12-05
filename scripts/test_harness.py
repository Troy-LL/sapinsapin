#!/usr/bin/env python3
"""Local listening test for non-technical testers (Gradio)."""

import csv
import random
from datetime import datetime, timezone
from pathlib import Path

import gradio as gr
import numpy as np
import soundfile as sf

from diin.lines import read_lines
from diin.voice.synth import SAMPLE_RATE, load_engine, synthesize

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "lines.csv"
RESULTS_CSV = ROOT / "data" / "listener_results.csv"
CACHE = ROOT / "output" / ".cache"

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = load_engine(CACHE)
    return _engine


def synth_pair(plain: str, respelled: str | None = None) -> tuple[tuple[int, np.ndarray], tuple[int, np.ndarray]]:
    eng = get_engine()
    diin_text = respelled if respelled else plain
    a = synthesize(eng, plain)
    b = synthesize(eng, diin_text)
    return (SAMPLE_RATE, a), (SAMPLE_RATE, b)


def load_line_choices():
    rows = read_lines(DEFAULT_DATA)
    return [(f"{r['id']}: {r['plain']}", r["id"]) for r in rows]


def play_line(line_id: str, blind: bool):
    rows = {r["id"]: r for r in read_lines(DEFAULT_DATA)}
    row = rows[line_id]
    default_audio, diin_audio = synth_pair(row["plain"], row["respelled"])
    if blind and random.random() < 0.5:
        return diin_audio, default_audio, "A", "B"
    return default_audio, diin_audio, "Default", "Diin"


def save_result(tester: str, line_id: str, choice: str, note: str, label_a: str, label_b: str):
    if not tester.strip():
        return "Enter your name first."
    RESULTS_CSV.parent.mkdir(parents=True, exist_ok=True)
    write_header = not RESULTS_CSV.exists()
    with RESULTS_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if write_header:
            w.writerow(["timestamp_utc", "tester", "line_id", "choice", "note", "label_a", "label_b"])
        w.writerow([
            datetime.now(timezone.utc).isoformat(),
            tester.strip(),
            line_id,
            choice,
            note or "",
            label_a,
            label_b,
        ])
    return f"Saved to {RESULTS_CSV}"


def play_custom(plain: str, respelled: str):
    if not plain.strip():
        return None, None
    d, i = synth_pair(plain.strip(), (respelled or plain).strip())
    return d, i


def build_ui():
    ids = load_line_choices()
    with gr.Blocks(title="Diin listening test") as demo:
        gr.Markdown("# Diin listening test\nCompare **Default** (plain text) and **Diin** (respelled stress). Same SpeechT5 voice.")
        tester = gr.Textbox(label="Your name", placeholder="e.g. Lola")
        line = gr.Dropdown(choices=ids, label="Prepared line", value=ids[0][1] if ids else None)
        blind = gr.Checkbox(label="Blind A/B (swap order randomly)", value=False)
        play_btn = gr.Button("Play both", variant="primary", size="lg")
        label_a = gr.Textbox(label="Clip A label", interactive=False)
        label_b = gr.Textbox(label="Clip B label", interactive=False)
        audio_a = gr.Audio(label="Clip A", type="numpy")
        audio_b = gr.Audio(label="Clip B", type="numpy")
        choice = gr.Radio(
            choices=[
                "A sounds more natural / correct stress",
                "B sounds more natural / correct stress",
                "No difference",
                "Both bad",
            ],
            label="Your pick",
        )
        note = gr.Textbox(label="Note (optional)")
        save_btn = gr.Button("Save answer", size="lg")
        status = gr.Textbox(label="Status", interactive=False)
        gr.Markdown("## Try your own sentence")
        custom_plain = gr.Textbox(label="Plain text (Default)")
        custom_diin = gr.Textbox(label="Respelled text (Diin)", placeholder="e.g. pi-TO ang anak nila.")
        custom_btn = gr.Button("Synthesize custom pair")
        custom_default = gr.Audio(label="Custom Default")
        custom_diin_audio = gr.Audio(label="Custom Diin")

        state_a = gr.State("Default")
        state_b = gr.State("Diin")

        def on_play(lid, do_blind):
            a, b, la, lb = play_line(lid, do_blind)
            return a, b, la, lb, la, lb

        play_btn.click(on_play, [line, blind], [audio_a, audio_b, label_a, label_b, state_a, state_b])
        save_btn.click(save_result, [tester, line, choice, note, state_a, state_b], status)
        custom_btn.click(play_custom, [custom_plain, custom_diin], [custom_default, custom_diin_audio])
    return demo


def main():
    demo = build_ui()
    demo.launch(server_name="127.0.0.1", show_error=True)


if __name__ == "__main__":
    main()