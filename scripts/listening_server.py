#!/usr/bin/env python3
"""Local listening tester: FastAPI + static HTML. Loads SpeechT5 once; re-reads CSV/YAML each request."""

from __future__ import annotations

import base64
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from diin.lines import read_lines, update_line
from diin.listening.log import append_listener_pick
from diin.voice.config import load_voice_settings
from diin.voice.hosted import HostedTtsError, api_key_configured
from diin.voice.render import render_clip
from diin.voice.synth import get_engine
from diin.voice.xvector import load_speaker_for_settings
from diin.voice.wav_io import encode_wav

ROOT = Path(__file__).resolve().parents[1]
WEB_LISTENER = ROOT / "web" / "listener"
WEB_LANDING = ROOT / "web" / "landing"
WEB_SHARED = ROOT / "web" / "shared"
SAMPLES_IMPROVED = ROOT / "samples" / "audio_quality" / "improved"
LINES_CSV = ROOT / "data" / "lines.csv"
RESULTS_CSV = ROOT / "data" / "listener_results.csv"
CACHE = ROOT / "output" / ".cache"
DEFAULT_PORT = 8765


def _lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_voice_settings()
    get_engine(CACHE, settings)
    load_speaker_for_settings(CACHE, settings.active_speaker, settings.speakers)
    yield


app = FastAPI(title="Diin", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=WEB_LISTENER / "assets"), name="assets")
app.mount("/landing/assets", StaticFiles(directory=WEB_LANDING / "assets"), name="landing_assets")
app.mount("/shared", StaticFiles(directory=WEB_SHARED), name="shared")
if SAMPLES_IMPROVED.is_dir():
    app.mount(
        "/samples/audio_quality/improved",
        StaticFiles(directory=SAMPLES_IMPROVED),
        name="samples_improved",
    )


class SynthesizeBody(BaseModel):
    text: str
    speaker: str | None = None
    backend: Literal["local", "hosted"] = "local"
    hosted_voice: str | None = None


class RespellingsBody(BaseModel):
    respell_a: str = ""
    respell_b: str = ""
    respell_c: str = ""


class PickBody(BaseModel):
    tester: str
    line_id: str
    pick: str
    chosen_text: str = ""
    note: str = ""
    backend: str = "local"
    hosted_voice: str = ""
    voice_settings: str = ""
    candidate_labels: str = ""


@app.get("/")
def landing_page():
    return FileResponse(WEB_LANDING / "index.html")


@app.get("/listen")
def listener_page():
    return FileResponse(WEB_LISTENER / "index.html")


@app.get("/api/meta")
def api_meta():
    cfg = load_voice_settings()
    backends = ["local"]
    if api_key_configured():
        backends.append("hosted")
    return {
        "lines_path": str(LINES_CSV.relative_to(ROOT)),
        "config_path": "config/voice.yaml",
        "backends": backends,
        "default_backend": cfg.backend if cfg.backend in backends else "local",
        "speakers": list(cfg.speakers.keys()),
        "active_speaker": cfg.active_speaker,
        "hosted_voices": cfg.hosted_voices,
        "hosted_voice": cfg.hosted_voice,
        "hosted_available": api_key_configured(),
    }


@app.get("/api/lines")
def api_lines():
    return {"lines": read_lines(LINES_CSV)}


@app.post("/api/synthesize")
def api_synthesize(body: SynthesizeBody):
    try:
        wav, sr, snap, stats = render_clip(
            body.text,
            cache_dir=CACHE,
            speaker_key=body.speaker,
            backend=body.backend,
            hosted_voice=body.hosted_voice,
        )
    except HostedTtsError as err:
        raise HTTPException(status_code=400, detail=err.message) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return {
        "sample_rate": sr,
        "stats": stats,
        "settings": snap,
        "audio_base64": base64.b64encode(encode_wav(wav, sr)).decode("ascii"),
    }


@app.post("/api/lines/{line_id}/respellings")
def api_save_respellings(line_id: str, body: RespellingsBody):
    try:
        update_line(
            LINES_CSV,
            line_id,
            respell_a=body.respell_a,
            respell_b=body.respell_b,
            respell_c=body.respell_c,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=f"Unknown line {line_id}") from err
    return {"ok": True, "line_id": line_id}


@app.post("/api/picks")
def api_log_pick(body: PickBody):
    append_listener_pick(
        RESULTS_CSV,
        tester=body.tester,
        line_id=body.line_id,
        pick=body.pick,
        chosen_text=body.chosen_text,
        note=body.note,
        backend=body.backend,
        hosted_voice=body.hosted_voice,
        voice_settings=body.voice_settings,
        candidate_labels=body.candidate_labels,
    )
    return {"ok": True, "path": str(RESULTS_CSV.relative_to(ROOT))}


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (0.0.0.0 for same Wi-Fi)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    lan = _lan_ip()
    print("Diin")
    print(f"  Landing (this laptop):  http://127.0.0.1:{args.port}/")
    print(f"  Listening test:         http://127.0.0.1:{args.port}/listen")
    if lan:
        print(f"  Same Wi-Fi landing:     http://{lan}:{args.port}/")
        print(f"  Same Wi-Fi listen:      http://{lan}:{args.port}/listen")
    print(f"  Source files:    {LINES_CSV.name} + config/voice.yaml (re-read every Play)")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()