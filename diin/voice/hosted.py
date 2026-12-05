import io
import json
import os
import urllib.error
import urllib.request

import numpy as np
import soundfile as sf

HOSTED_SAMPLE_RATE = 24_000
MAX_INPUT_CHARS = 450
DEFAULT_API_BASE = "https://api.nyolab.ai"
DEFAULT_MODEL = "halohalo/tts-fil"

DEFAULT_HOSTED_VOICES = [
    "FIL_0078",
    "FIL_0081",
    "FIL_0079",
    "FIL_0113",
    "FIL_0107",
    "FIL_0135",
    "FIL_0084",
    "FIL_0051",
    "FIL_0059",
    "FIL_0115",
]


class HostedTtsError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def api_key_configured() -> bool:
    return bool(os.environ.get("SAPIN_API_KEY", "").strip())


def extract_http_error_message(err: urllib.error.HTTPError) -> str:
    try:
        raw = err.read().decode("utf-8", errors="replace")
        payload = json.loads(raw)
        if isinstance(payload, dict):
            nested = payload.get("error")
            if isinstance(nested, dict) and nested.get("message"):
                return str(nested["message"])
            for key in ("message", "detail", "error"):
                if payload.get(key) and not isinstance(payload[key], dict):
                    return str(payload[key])
        return raw.strip()[:500] or f"HTTP {err.code}"
    except (json.JSONDecodeError, OSError, TypeError):
        return f"HTTP {err.code} {err.reason}"


def synthesize_hosted(
    text: str,
    *,
    voice: str,
    model: str = DEFAULT_MODEL,
    api_base: str = DEFAULT_API_BASE,
) -> tuple[np.ndarray, int]:
    key = os.environ.get("SAPIN_API_KEY", "").strip()
    if not key:
        raise HostedTtsError("SAPIN_API_KEY is not set on this machine (server-side only).")
    cleaned = text.strip()
    if not cleaned:
        raise HostedTtsError("Input text is empty.")
    if len(cleaned) > MAX_INPUT_CHARS:
        raise HostedTtsError(f"Input is {len(cleaned)} characters; maximum is {MAX_INPUT_CHARS}.")

    url = api_base.rstrip("/") + "/v1/audio/speech"
    payload = json.dumps({"model": model, "input": cleaned, "voice": voice}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read()
    except urllib.error.HTTPError as err:
        raise HostedTtsError(extract_http_error_message(err)) from err
    except urllib.error.URLError as err:
        raise HostedTtsError(f"Could not reach hosted API: {err.reason}") from err

    wav, sample_rate = sf.read(io.BytesIO(data), dtype="float32")
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    return np.asarray(wav, dtype=np.float32), int(sample_rate)