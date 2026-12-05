"""Private Boses relay and listening page. Run with `python -m diin.grokbot`."""

import argparse
import hmac
import json
import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from diin.pronunciation import prepare
from diin.voice.boses import BosesClient, BosesError
from diin.voice.local import LocalVoiceError, load_voice

WEB = Path(__file__).resolve().parents[1] / "web"
DEFAULT_DICTIONARY = Path("output/grokbot/dictionary.sqlite3")
MAX_TEXT = 4096
MAX_JSON = MAX_TEXT * 12 + 512  # allow escaped non-BMP characters, plus envelope


async def read_reply(request: Request) -> tuple[str, str]:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send JSON with the text of Grokbot’s reply.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_JSON:
            raise HTTPException(413, "Reply is too long.")
        body.extend(chunk)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise HTTPException(400, "Invalid JSON.") from None
    if not isinstance(payload, dict) or payload.keys() - {"text", "mode"}:
        raise HTTPException(400, "Expected text and optional mode only.")
    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(422, "Enter a reply to speak.")
    if len(text) > MAX_TEXT:
        raise HTTPException(413, f"Keep the reply within {MAX_TEXT} characters.")
    if any(0xD800 <= ord(c) <= 0xDFFF or (ord(c) < 32 and c not in "\n\r\t") for c in text):
        raise HTTPException(422, "Reply contains invalid text characters.")
    mode = payload.get("mode", "diin")
    if mode not in ("default", "diin"):
        raise HTTPException(422, "Mode must be default or diin.")
    return text, mode


def select_backend(pinned: str | None, env_value: str, api_key: str) -> str:
    """`local` or `boses`. Empty or auto uses Boses only when an API key is set."""
    choice = (env_value if pinned is None else pinned).strip().lower()
    if choice in ("", "auto"):
        return "boses" if api_key.strip() else "local"
    if choice not in ("local", "boses"):
        raise ValueError("Backend must be local, boses, or auto.")
    return choice


def create_app(*, dictionary=None, synthesize=None, token=None, backend=None) -> FastAPI:
    """Inject a transport for offline tests; real clients cannot choose a model or voice.

    `backend` pins local or boses. None reads GROKBOT_TTS_BACKEND on each request.
    With no key, and when Boses fails, the relay renders with the local CPU voice.
    """
    app = FastAPI(title="Grokbot voice", docs_url=None, redoc_url=None, openapi_url=None)
    dictionary = Path(dictionary or os.getenv("DIIN_DICTIONARY") or DEFAULT_DICTIONARY)
    token = os.environ.get("GROKBOT_TOKEN", "") if token is None else token
    pinned = backend
    if not token:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/voice.js")
    def javascript():
        return FileResponse(WEB / "voice.js", media_type="text/javascript")

    @app.get("/voice.css")
    def stylesheet():
        return FileResponse(WEB / "voice.css", media_type="text/css")

    def chosen_backend() -> str:
        try:
            return select_backend(pinned, os.getenv("GROKBOT_TTS_BACKEND", ""), os.getenv("SAPIN_API_KEY", ""))
        except ValueError as exc:
            raise HTTPException(500, str(exc)) from exc

    @app.get("/voice")
    def voice():
        choice = chosen_backend()
        return {
            "backend": choice,
            "sample_rate_hz": 24000,
            "channels": 1,
            "pcm": "s16le",
            "speaker": "FIL_0078" if choice == "boses" else "grokbot-tl",
        }

    def render_local(spoken: str) -> bytes:
        try:
            return load_voice().speak(spoken)
        except LocalVoiceError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/speak")
    async def speak(request: Request):
        if token and not hmac.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()
        ):
            raise HTTPException(401, "This relay requires its device access token.")
        origin = request.headers.get("origin")
        host = request.headers.get("host")
        if origin and origin not in (f"http://{host}", f"https://{host}"):
            raise HTTPException(403, "Use the listening page served by this relay.")
        text, mode = await read_reply(request)

        def render():
            spoken = prepare(text, dictionary) if mode == "diin" else text
            fallback = False
            if synthesize is not None:
                audio = synthesize(spoken)
                used = "injected"
            else:
                choice = chosen_backend()
                if choice == "local":
                    audio = render_local(spoken)
                    used = "local"
                else:
                    try:
                        audio = BosesClient().speak(spoken)
                        used = "boses"
                    except BosesError as exc:
                        try:
                            audio = load_voice().speak(spoken)
                        except LocalVoiceError as local_exc:
                            raise BosesError(
                                f"{exc} Local voice was also unavailable: {local_exc}"
                            ) from local_exc
                        used = "local"
                        fallback = True
            return Response(audio, media_type="audio/wav", headers={
                "Cache-Control": "no-store",
                "X-Diin-Changed": str(spoken != text).lower(),
                "X-Grokbot-Backend": used,
                "X-Grokbot-Fallback": str(fallback).lower(),
                "Content-Disposition": f'inline; filename="grokbot-{mode}.wav"',
            })

        try:
            return await run_in_threadpool(render)
        except BosesError as exc:
            raise HTTPException(502, str(exc)) from exc

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--backend", choices=("auto", "local", "boses"), default=None,
                        help="auto uses Boses when SAPIN_API_KEY is set, otherwise the local CPU voice.")
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost") and not os.getenv("GROKBOT_TOKEN"):
        parser.error("Set GROKBOT_TOKEN before listening beyond localhost.")
    pinned = None if args.backend in (None, "auto") else args.backend
    uvicorn.run(create_app(backend=pinned), host=args.host, port=args.port, access_log=False)


if __name__ == "__main__":
    main()
