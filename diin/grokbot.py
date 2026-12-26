"""Private Boses relay and listening page. Run with `python -m diin.grokbot`."""

import argparse
import hmac
import json
import os
import sqlite3
import unicodedata
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from diin.pronunciation import prepare, strip_tuldik
from diin.voice.boses import BosesClient, BosesError

WEB = Path(__file__).resolve().parents[1] / "web" / "grokbot"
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
    text = unicodedata.normalize("NFC", text)
    if not strip_tuldik(text).strip():
        raise HTTPException(422, "Enter a reply to speak.")
    return text, mode


def create_app(*, dictionary=None, synthesize=None, token=None) -> FastAPI:
    """Inject a transport for offline tests; real clients cannot choose a model or voice."""
    app = FastAPI(title="Grokbot voice", docs_url=None, redoc_url=None, openapi_url=None)
    dictionary = Path(dictionary or os.getenv("DIIN_DICTIONARY") or DEFAULT_DICTIONARY)
    token = (os.environ.get("GROKBOT_TOKEN", "") if token is None else token).strip()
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

    @app.post("/speak")
    async def speak(request: Request):
        if not token and (not request.client or request.client.host not in ("127.0.0.1", "::1")):
            raise HTTPException(403, "Only local clients may use a relay without a device token.")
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
            try:
                spoken = prepare(text, dictionary) if mode == "diin" else strip_tuldik(text)
            except (sqlite3.Error, OSError, TypeError, ValueError):
                raise HTTPException(503, "Cannot load the pronunciation dictionary.") from None
            if synthesize is None and not os.getenv("SAPIN_API_KEY", "").strip():
                raise HTTPException(503, "Configure SAPIN_API_KEY on the speech server first.")
            audio = (synthesize or BosesClient().speak)(spoken)
            return Response(audio, media_type="audio/wav", headers={
                "Cache-Control": "no-store",
                "X-Diin-Changed": str(spoken != text).lower(),
                "Content-Disposition": f'inline; filename="grokbot-{mode}.wav"',
            })

        try:
            return await run_in_threadpool(render)
        except BosesError as exc:
            raise HTTPException(502, str(exc)) from exc

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1", "localhost"))
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    uvicorn.run(create_app(), host=args.host, port=args.port, access_log=False)


if __name__ == "__main__":
    main()
