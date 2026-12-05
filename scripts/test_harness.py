#!/usr/bin/env python3
"""Local listening test: data/lines.csv + config/voice.yaml are the source of truth."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import gradio as gr

from diin.lines import read_lines, update_line
from diin.voice.config import load_voice_settings
from diin.voice.hosted import HostedTtsError, api_key_configured
from diin.voice.render import audio_for_gradio, render_clip

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "lines.csv"
RESULTS_CSV = ROOT / "data" / "listener_results.csv"
CACHE = ROOT / "output" / ".cache"


def reload_table():
    return read_lines(DEFAULT_DATA)


def load_line_dropdown():
    rows = reload_table()
    return gr.update(choices=[(f"{r['id']}: {r['plain']}", r["id"]) for r in rows])


def fill_line_fields(line_id: str):
    if not line_id:
        return ("",) * 7
    row = next(r for r in reload_table() if r["id"] == line_id)
    return (
        row.get("plain", ""),
        row.get("tuldik", ""),
        row.get("respell_a", ""),
        row.get("respell_b", ""),
        row.get("respell_c", ""),
        row.get("meaning", ""),
        row.get("notes", ""),
    )


def backend_choices():
    cfg = load_voice_settings()
    choices = ["local"]
    if api_key_configured():
        choices.append("hosted")
    return choices, cfg.backend if cfg.backend in choices else "local"


def hosted_voice_choices():
    return load_voice_settings().hosted_voices


def _safe_render(text: str, speaker_key: str, backend: str, hosted_voice: str):
    try:
        result = render_clip(
            text,
            cache_dir=CACHE,
            speaker_key=speaker_key or None,
            backend=backend,
            hosted_voice=hosted_voice or None,
        )
        return audio_for_gradio(result), result[3], result[2], ""
    except HostedTtsError as err:
        return None, "", "", err.message
    except ValueError as err:
        return None, "", "", str(err)
    except Exception as err:
        return None, "", "", f"{type(err).__name__}: {err}"


def play_candidates(
    line_id: str,
    speaker_key: str,
    backend: str,
    hosted_voice: str,
    plain: str,
    tuldik: str,
    ra: str,
    rb: str,
    rc: str,
):
    _ = line_id
    settings_snap = ""
    err_parts: list[str] = []
    if backend == "hosted":
        variant_inputs = [
            ("default", plain),
            ("tuldik", tuldik or plain),
            ("respell_b", rb),
            ("respell_c", rc),
        ]
    else:
        variant_inputs = [
            ("default", plain),
            ("respell_a", ra),
            ("respell_b", rb),
            ("respell_c", rc),
        ]

    audios = []
    labels = []
    texts = []
    for label, text in variant_inputs:
        t = (text or "").strip()
        if label != "default" and not t:
            audios.append(None)
            labels.append(f"{label} (empty)")
            texts.append("")
            continue
        audio, stats, snap, err = _safe_render(t or plain, speaker_key, backend, hosted_voice)
        if snap:
            settings_snap = snap
        if err:
            err_parts.append(f"{label}: {err}")
            audios.append(None)
            labels.append(label)
            texts.append(t)
            continue
        audios.append(audio)
        labels.append(f"{label} ({stats})" if stats else label)
        texts.append(t)

    status = "; ".join(err_parts) if err_parts else "Rendered (re-read CSV + voice.yaml)"
    while len(audios) < 4:
        audios.append(None)
    return audios[0], audios[1], audios[2], audios[3], json.dumps({"labels": labels, "texts": texts}), settings_snap, status


def play_one_respell(speaker_key: str, backend: str, hosted_voice: str, tuldik: str, ra: str):
    text = (tuldik if backend == "hosted" else ra) or ""
    audio, stats, snap, err = _safe_render(text, speaker_key, backend, hosted_voice)
    if err:
        return None, err, snap
    return audio, stats, snap


def save_respelling_to_csv(line_id: str, respell_a: str, respell_b: str, respell_c: str):
    update_line(
        DEFAULT_DATA,
        line_id,
        respell_a=respell_a,
        respell_b=respell_b,
        respell_c=respell_c,
    )
    return f"Saved respellings for {line_id} to {DEFAULT_DATA}"


def save_listener_pick(
    tester: str,
    line_id: str,
    pick: str,
    note: str,
    meta_json: str,
    settings_snap: str,
    backend: str,
    hosted_voice: str,
):
    if not tester.strip():
        return "Enter your name first."
    meta = json.loads(meta_json or "{}")
    texts = meta.get("texts", [])
    labels = meta.get("labels", [])
    index = {"default": 0, "respell_a": 1, "respell_b": 2, "respell_c": 3, "tuldik": 1}.get(pick, -1)
    chosen_text = texts[index] if 0 <= index < len(texts) else ""
    RESULTS_CSV.parent.mkdir(parents=True, exist_ok=True)
    write_header = not RESULTS_CSV.exists()
    with RESULTS_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if write_header:
            w.writerow([
                "timestamp_utc",
                "tester",
                "line_id",
                "pick",
                "chosen_respelling",
                "note",
                "backend",
                "hosted_voice",
                "voice_settings",
                "candidate_labels",
            ])
        w.writerow([
            datetime.now(timezone.utc).isoformat(),
            tester.strip(),
            line_id,
            pick,
            chosen_text,
            note or "",
            backend,
            hosted_voice if backend == "hosted" else "",
            settings_snap,
            "|".join(labels),
        ])
    return f"Saved to {RESULTS_CSV}"


def custom_pair(speaker_key: str, backend: str, hosted_voice: str, plain: str, diin_text: str, tuldik: str):
    diin = (tuldik if backend == "hosted" else (diin_text or plain)) or plain
    d0, _, _, e0 = _safe_render(plain, speaker_key, backend, hosted_voice)
    d1, _, _, e1 = _safe_render(diin, speaker_key, backend, hosted_voice)
    err = "; ".join(x for x in (e0, e1) if x)
    return d0, d1, err or "Rendered custom pair"


def build_ui():
    rows = reload_table()
    first_id = rows[0]["id"] if rows else None
    cfg = load_voice_settings()
    backends, default_backend = backend_choices()
    hosted_voices = hosted_voice_choices()
    hosted_hint = (
        "Hosted Orpheus (`halohalo/tts-fil`, 24 kHz) uses **tuldik** text for Diin. "
        "Key stays on the server (`SAPIN_API_KEY`); this page only proxies."
        if api_key_configured()
        else "Hosted backend **unavailable** — export `SAPIN_API_KEY` before starting the harness."
    )

    with gr.Blocks(title="Diin tweak and listen") as demo:
        gr.Markdown(
            "# Diin tweak and listen\n"
            "Source files: `data/lines.csv` + `config/voice.yaml`. "
            "Each **Play** re-reads them (no app restart). "
            "**Reload lines from disk** after edits in Excel/Sheets.\n\n"
            f"{hosted_hint}"
        )
        tester = gr.Textbox(label="Your name")
        reload_btn = gr.Button("Reload lines from disk", size="lg")
        line = gr.Dropdown(
            label="Line",
            choices=[(f"{r['id']}: {r['plain']}", r["id"]) for r in rows],
            value=first_id,
        )
        backend = gr.Radio(label="Voice backend", choices=backends, value=default_backend)
        speaker = gr.Dropdown(
            label="Local speaker (SpeechT5, config/voice.yaml)",
            choices=list(cfg.speakers.keys()),
            value=cfg.active_speaker,
            visible=default_backend == "local",
        )
        hosted_voice = gr.Dropdown(
            label="Hosted voice (Orpheus FIL_*)",
            choices=hosted_voices,
            value=cfg.hosted_voice,
            visible=default_backend == "hosted" and api_key_configured(),
        )

        plain = gr.Textbox(label="Plain (Default)")
        tuldik = gr.Textbox(label="Tuldik (hosted Diin uses this)")
        respell_a = gr.Textbox(label="Respell A (local SpeechT5)")
        respell_b = gr.Textbox(label="Respell B")
        respell_c = gr.Textbox(label="Respell C")
        meaning = gr.Textbox(label="Meaning", interactive=False)
        notes = gr.Textbox(label="Notes", interactive=False)

        play_btn = gr.Button("Play default + variants A/B/C", variant="primary", size="lg")
        play_one_btn = gr.Button("Play Diin variant only (Respell A or Tuldik)", size="lg")
        save_csv_btn = gr.Button("Save respell A/B/C to lines.csv", size="lg")
        status = gr.Textbox(label="Status", interactive=False)
        one_stats = gr.Textbox(label="Last clip stats", interactive=False)

        aud_default = gr.Audio(label="Default", type="numpy")
        aud_a = gr.Audio(label="Variant A", type="numpy")
        aud_b = gr.Audio(label="Variant B", type="numpy")
        aud_c = gr.Audio(label="Variant C", type="numpy")

        pick = gr.Radio(
            label="Best sounding / correct stress",
            choices=["default", "respell_a", "tuldik", "respell_b", "respell_c", "no difference", "all bad"],
        )
        note = gr.Textbox(label="Note")
        save_pick_btn = gr.Button("Save pick to listener_results.csv", size="lg")
        meta_state = gr.State("{}")
        settings_state = gr.State("")

        gr.Markdown("### Custom sentence")
        custom_plain = gr.Textbox(label="Plain")
        custom_diin = gr.Textbox(label="Respelled (local) or ignored when hosted")
        custom_tuldik = gr.Textbox(label="Tuldik (hosted Diin)")
        custom_btn = gr.Button("Play custom pair")
        custom_def = gr.Audio(label="Custom default")
        custom_diin_aud = gr.Audio(label="Custom Diin")
        custom_status = gr.Textbox(label="Custom status", interactive=False)

        def on_backend_change(choice: str):
            return (
                gr.update(visible=choice == "local"),
                gr.update(visible=choice == "hosted" and api_key_configured()),
            )

        backend.change(on_backend_change, backend, [speaker, hosted_voice])

        line.change(fill_line_fields, line, [plain, tuldik, respell_a, respell_b, respell_c, meaning, notes])
        reload_btn.click(load_line_dropdown, None, line)
        reload_btn.click(fill_line_fields, line, [plain, tuldik, respell_a, respell_b, respell_c, meaning, notes])

        play_btn.click(
            play_candidates,
            [line, speaker, backend, hosted_voice, plain, tuldik, respell_a, respell_b, respell_c],
            [aud_default, aud_a, aud_b, aud_c, meta_state, settings_state, status],
        )
        play_one_btn.click(
            play_one_respell,
            [speaker, backend, hosted_voice, tuldik, respell_a],
            [aud_a, one_stats, settings_state],
        )
        save_csv_btn.click(save_respelling_to_csv, [line, respell_a, respell_b, respell_c], status)
        save_pick_btn.click(
            save_listener_pick,
            [tester, line, pick, note, meta_state, settings_state, backend, hosted_voice],
            status,
        )
        custom_btn.click(
            custom_pair,
            [speaker, backend, hosted_voice, custom_plain, custom_diin, custom_tuldik],
            [custom_def, custom_diin_aud, custom_status],
        )

        demo.load(fill_line_fields, inputs=line, outputs=[plain, tuldik, respell_a, respell_b, respell_c, meaning, notes])
    return demo


def main():
    build_ui().launch(server_name="127.0.0.1", show_error=True)


if __name__ == "__main__":
    main()