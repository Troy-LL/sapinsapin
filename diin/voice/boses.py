"""Server-side, non-streaming Boses transport (https://boses.sapinsapin.ai/quickstart)."""

import http.client
import io
import json
import os
import re
import time
import unicodedata
import wave
from email.utils import parsedate_to_datetime

from diin.pcm import MAX_WAV_BYTES, SAMPLE_RATE, pcm_frames


HOST = "api.nyolab.ai"
MODEL = "halohalo/tts-fil"
VOICE = "FIL_0078"
MAX_INPUT_CHARS = 450
_ATTEMPTS = 3
_MAX_RETRY_DELAY = 10
_SPEECH_TIMEOUT = 120  # socket I/O timeout, including reading the response
_METADATA_TIMEOUT = 10
_MAX_AUDIO_BYTES = 32 * 1024 * 1024  # per 450-character request
_MAX_METADATA_BYTES = 1024 * 1024
_RETRYABLE = {429, 503}  # documented admission/busy/engine-unavailable responses


class BosesError(RuntimeError):
    """Configuration, input, provider, or audio error. No partial audio is returned."""


_BOUNDARIES = tuple(re.compile(pattern) for pattern in (
    r"""[.!?…]+["'”’)\]]*(?=\s)|(?=[\r\n])""",  # sentence or line
    r"[,;:\u2014\u2013](?=\s)",  # clause
    r"(?=\s)",  # word
))


def _chunks(text: str):
    if not isinstance(text, str) or not text.strip():
        raise BosesError("Boses needs nonempty text.")
    text = text.strip()
    start = 0
    while start < len(text):
        end = min(start + MAX_INPUT_CHARS, len(text))
        if end < len(text):
            for pattern in _BOUNDARIES:
                # Include one lookahead character for punctuation/space at the limit.
                cut = max((m.end() for m in pattern.finditer(text, start, end + 1)
                           if start < m.end() <= end), default=None)
                if cut is not None:
                    end = cut
                    break
            else:
                # Unbroken word: preserve every character and keep tuldik on its vowel.
                while end > start and unicodedata.category(text[end]).startswith("M"):
                    end -= 1
                if end == start:
                    raise BosesError("A character and its combining marks exceed the input limit.")
        yield text[start:end].rstrip()
        start = end
        while start < len(text) and text[start].isspace():
            start += 1


def _retry_delay(header: str | None, attempt: int) -> float:
    """Honor seconds or an HTTP date. Don't retry earlier than a long server delay."""
    if header:
        header = header.strip()
        if re.fullmatch(r"[0-9]+", header):
            delay = float(header)
        else:
            try:
                date = parsedate_to_datetime(header)
                delay = max(0.0, date.timestamp() - time.time())
            except (TypeError, ValueError, OverflowError, OSError):
                delay = 2 ** attempt
        if delay > _MAX_RETRY_DELAY:
            raise BosesError("Boses Retry-After exceeds the retry budget; try again later.")
        return delay
    return 2 ** attempt


def _read_body(response: http.client.HTTPResponse, limit: int) -> bytes:
    if response.getheader("Content-Range") is not None:
        raise BosesError("Boses returned a partial response.")
    length = response.getheader("Content-Length")
    if length is not None:
        if not re.fullmatch(r"[0-9]{1,20}", length) or int(length) > limit:
            raise BosesError("Boses response length is invalid or too large.")
    data = response.read(limit + 1)
    if len(data) > limit or (length is not None and len(data) != int(length)):
        raise BosesError("Boses response length is invalid or incomplete.")
    return data


class BosesClient:
    """Fixed HTTPS client for halohalo/tts-fil, FIL_0078. Reads SAPIN_API_KEY at construction.

    Neither construction nor importing this module contacts the service. Missing or
    invalid credentials raise BosesError. check() is a live metadata-only preflight;
    speak(text) returns the complete WAV as bytes or raises BosesError.

    At most three attempts per request on HTTP 429/503 or a safe timeout (before
    sending, or on GET). Honor Retry-After up to 10 seconds; fail if it asks for
    longer. A timeout after sending speech is not replayed. Socket timeouts are
    10 seconds for metadata and 120 seconds for speech.
    """

    def __init__(self):
        self._key = os.environ.get("SAPIN_API_KEY", "").strip()
        if not self._key:
            raise BosesError("SAPIN_API_KEY is not set on the server.")
        if not re.fullmatch(r"[\x21-\x7e]+", self._key):
            raise BosesError("SAPIN_API_KEY has an invalid format.")

    def _request(self, path: str, *, body: bytes | None = None) -> bytes:
        """One fixed-origin request; http.client does not follow Location headers."""
        method = "POST" if body is not None else "GET"
        headers = {}
        if path != "/healthz":
            headers["Authorization"] = f"Bearer {self._key}"
        if body is not None:
            headers.update({"Content-Type": "application/json", "Accept": "audio/wav"})
        for attempt in range(_ATTEMPTS):
            timeout = _SPEECH_TIMEOUT if body is not None else _METADATA_TIMEOUT
            conn = http.client.HTTPSConnection(HOST, timeout=timeout)
            sent_or_sending = False
            retry_after = None
            try:
                conn.connect()  # A connect timeout is safe to retry even for POST.
                sent_or_sending = True
                conn.request(method, path, body=body, headers=headers)
                with conn.getresponse() as response:
                    status = response.status
                    if status == 200:
                        return _read_body(response, _MAX_AUDIO_BYTES if body is not None else _MAX_METADATA_BYTES)
                    if status not in _RETRYABLE or attempt + 1 == _ATTEMPTS:
                        raise BosesError(f"Boses {path} returned HTTP {status}.")
                    retry_after = response.getheader("Retry-After")
            except TimeoutError:
                # A POST may already be rendering. Don't silently buy a second render.
                if (body is not None and sent_or_sending) or attempt + 1 == _ATTEMPTS:
                    raise BosesError(f"Boses {path} timed out.") from None
            except (OSError, http.client.HTTPException):
                raise BosesError(f"Boses {path} connection failed or response was incomplete.") from None
            finally:
                conn.close()
            time.sleep(_retry_delay(retry_after, attempt))
        raise AssertionError("unreachable")

    def _metadata(self, path: str) -> dict:
        raw = self._request(path)
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            value = None
        if not isinstance(value, dict):
            raise BosesError(f"Boses {path} did not return a JSON object.")
        return value

    def check(self) -> dict:
        """GET /healthz and authenticated /v1/models, without synthesizing audio.

        Return {"ok": True, "model": MODEL, "voice": VOICE} if the gateway is
        healthy and lists both the model and its speaker. Any failed check raises
        BosesError. An actual speak() call is still needed to verify a render.
        """
        health = self._metadata("/healthz")
        if health.get("ok") is not True:
            raise BosesError("Boses /healthz did not report a healthy service.")
        models = self._metadata("/v1/models").get("data")
        for model in models if isinstance(models, list) else ():
            if not isinstance(model, dict) or model.get("id") != MODEL:
                continue
            voices = model.get("voices")
            if isinstance(voices, list) and any(
                v == VOICE or (isinstance(v, dict) and v.get("id") == VOICE) for v in voices
            ):
                return {"ok": True, "model": MODEL, "voice": VOICE}
            raise BosesError(f"Boses /v1/models did not list speaker {VOICE} for {MODEL}.")
        raise BosesError(f"Boses /v1/models did not list {MODEL}.")

    def speak(self, text: str) -> bytes:
        """Render already-formatted text as one complete 24 kHz mono PCM16 RIFF/WAV.

        Split at sentence, clause, then word boundaries, or within a word only
        if it exceeds 450 characters. Join verified frames, never file headers.
        If *any* request or chunk fails, raise BosesError, never return a prefix.
        """
        output = io.BytesIO()
        with wave.open(output, "wb") as writer:
            writer.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            total_pcm = 0
            for chunk in _chunks(text):
                body = json.dumps({"model": MODEL, "voice": VOICE, "input": chunk,
                                   "response_format": "wav"}).encode("utf-8")
                try:
                    pcm = pcm_frames(self._request("/v1/audio/speech", body=body))
                except ValueError as exc:
                    raise BosesError(str(exc)) from exc
                total_pcm += len(pcm)
                if total_pcm + 44 > MAX_WAV_BYTES:
                    raise BosesError("Complete audio exceeds the device WAV size limit.")
                writer.writeframesraw(pcm)
        return output.getvalue()
