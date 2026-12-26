import http.client
import io
import json
import os
import struct
import unittest
import wave
from email.utils import formatdate
from unittest.mock import patch

from diin.voice import boses


KEY = "test-key-not-a-credential"
PCM_FMT = struct.pack("<HHIIHH", 1, 1, 24_000, 48_000, 2, 16)


def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)


def riff(*chunks):
    payload = b"WAVE" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


def wav(pcm=b"\x10\x00", fmt=PCM_FMT):
    return riff(chunk(b"fmt ", fmt), chunk(b"data", pcm))


class Reply(io.BytesIO):
    def __init__(self, data=b"", status=200, **headers):
        super().__init__(data)
        self.status = status
        self.headers = headers

    def getheader(self, name):
        return self.headers.get(name)


def metadata(value):
    return Reply(json.dumps(value).encode())


class BosesTests(unittest.TestCase):
    def setUp(self):
        self.enter_patch(patch.dict(os.environ, {"SAPIN_API_KEY": KEY}, clear=True))
        self.https = self.enter_patch(patch.object(http.client, "HTTPSConnection", autospec=True))
        self.conn = self.https.return_value
        self.sleep = self.enter_patch(patch.object(boses.time, "sleep"))
        self.client = boses.BosesClient()

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def queued(self, *responses):
        self.conn.getresponse.side_effect = responses

    def posted_text(self):
        return [json.loads(c.kwargs["body"])["input"] for c in self.conn.request.call_args_list]

    def test_missing_key_bad_key_and_blank_input_fail_before_network(self):
        for key in ("", "  ", KEY + "\r\nboom"):
            with self.subTest(key=key), patch.dict(os.environ, {"SAPIN_API_KEY": key}):
                with self.assertRaisesRegex(boses.BosesError, "SAPIN_API_KEY") as exc:
                    boses.BosesClient()
                self.assertNotIn(KEY, str(exc.exception))
        for text in ("", " \t\n"):
            with self.assertRaises(boses.BosesError):
                self.client.speak(text)
        self.https.assert_not_called()

    def test_fixed_request_and_complete_wav_preserve_formatted_text(self):
        first = "Íto ang unang pangungusap!"
        # Two long words cannot fit together; expect three requests, not a cut
        # in either word. Count Unicode characters, not UTF-8 bytes.
        second, third = "á" * 250 + ",", "ú" * 249 + "."
        pcm = [struct.pack("<hh", n, -n) for n in (32767, 123, 1)]
        provider_wavs = [riff(chunk(b"JUNK", b"abc"), chunk(b"fmt ", PCM_FMT),
                              chunk(b"data", p), chunk(b"LIST", b"info")) for p in pcm]
        self.queued(*(Reply(audio) for audio in provider_wavs))
        with patch.dict(os.environ, {"SAPIN_API_BASE": "http://example.invalid", "SAPIN_VOICE": "other"}):
            audio = self.client.speak("   " + " ".join((first, second, third)) + "\t")
        for call in self.https.call_args_list:
            self.assertEqual(call.args, ("api.nyolab.ai",))
            self.assertTrue(0 < call.kwargs["timeout"] <= 120)
        self.assertEqual(self.posted_text(), [first, second, third])
        for c in self.conn.request.call_args_list:
            self.assertEqual(c.args, ("POST", "/v1/audio/speech"))
            self.assertEqual(c.kwargs["headers"]["Authorization"], f"Bearer {KEY}")
            self.assertEqual(c.kwargs["headers"]["Content-Type"], "application/json")
            body = json.loads(c.kwargs["body"])
            self.assertEqual((body["model"], body["voice"], body["response_format"]),
                             ("halohalo/tts-fil", "FIL_0078", "wav"))
        self.assertEqual(struct.unpack_from("<I", audio, 4)[0], len(audio) - 8)
        with wave.open(io.BytesIO(audio), "rb") as reader:
            self.assertEqual(reader.getparams()[:4], (1, 2, 24_000, 6))
            self.assertEqual(reader.readframes(7), b"".join(pcm))

    def test_limit_at_word_boundary_and_unbroken_input_with_combining_marks(self):
        for text, expected in (
            ("á" * 450, ["á" * 450]),
            ("á" * 450 + " ó", ["á" * 450, "ó"]),
            ("ab " * 300, [("ab " * 150).strip()] * 2),
            ("a" * 449 + "o\u0301ó", ["a" * 449, "o\u0301ó"]),
            ("i" * 451, ["i" * 450, "i"]),
        ):
            with self.subTest(length=len(text)):
                self.conn.request.reset_mock()
                self.queued(*(Reply(wav()) for _ in expected))
                self.client.speak(text)
                self.assertEqual(self.posted_text(), expected)

    def test_paragraph_and_clause_breaks_before_word_fallback(self):
        for sep in (", ", "; ", "\n", "… ”\n"):
            with self.subTest(sep=sep):
                self.conn.request.reset_mock()
                self.queued(Reply(wav()), Reply(wav()))
                rest = ("the " * 100).strip()
                self.client.speak("a" * 60 + sep + rest)
                self.assertEqual(self.posted_text(), [("a" * 60 + sep).strip(), rest])

    def test_declared_and_actual_audio_lengths_and_format_must_agree(self):
        good = wav()
        fmt = chunk(b"fmt ", PCM_FMT)
        data = chunk(b"data", b"\x10\0")
        broken = [
            b"not a wav", good[:-1], good + b"x", good + good, riff(),
            riff(fmt, b"data\xfe\xff\xff\xff\x01\x02"),  # RIFF length correct, data length forged
            riff(fmt, b"data\x08\x00\x00\x00\x01\x02\x03\x04"),
            riff(fmt, chunk(b"data", b"")), riff(fmt, chunk(b"data", b"x")),
            riff(fmt, data, data), riff(data, fmt), riff(fmt, fmt, data),
            riff(fmt, data, b"JUNK\x03\0\0\0abc"), riff(fmt, data, b"bad"),
            wav(fmt=PCM_FMT[:15]), wav(fmt=PCM_FMT + b"\x01\x00"),
        ]
        for fields in ((3, 1, 24000, 48000, 2, 16), (1, 2, 24000, 96000, 4, 16),
                       (1, 1, 16000, 32000, 2, 16), (1, 1, 24000, 72000, 3, 24),
                       (1, 1, 24000, 48000, 1, 16), (1, 1, 24000, 18000, 2, 16)):
            broken.append(wav(fmt=struct.pack("<HHIIHH", *fields)))
        for index, value in enumerate(broken):
            with self.subTest(index=index):
                self.queued(Reply(value))
                with self.assertRaisesRegex(boses.BosesError, "WAV"):
                    self.client.speak("Tinig.")
        self.queued(Reply(good, **{"Content-Length": str(len(good) + 2)}))
        with self.assertRaisesRegex(boses.BosesError, "incomplete"):
            self.client.speak("Tinig.")
        self.sleep.assert_not_called()

    def test_partial_response_is_rejected_even_if_it_contains_a_valid_wave(self):
        self.queued(Reply(wav(), **{"Content-Range": "bytes 0-45/92"}))
        with self.assertRaises(boses.BosesError):
            self.client.speak("Kumusta.")

    def test_extensible_pcm_is_emitted_as_plain_pcm16(self):
        extensible = struct.pack("<H", 0xFFFE) + PCM_FMT[2:] + struct.pack("<HHI", 22, 16, 4)
        extensible += bytes.fromhex("0100000000001000800000aa00389b71")
        self.queued(Reply(wav(fmt=extensible)))
        self.assertEqual(self.client.speak("Tinig."), wav())

    def test_later_chunk_failure_never_returns_a_prefix_or_requests_next_chunk(self):
        for failure in (Reply(wav()[:-2]), Reply(status=401), http.client.IncompleteRead(b"RIFF")):
            with self.subTest(failure=type(failure)):
                self.conn.request.reset_mock()
                self.queued(Reply(wav()), failure)
                with self.assertRaises(boses.BosesError):
                    self.client.speak(" ".join(["á" * 250] * 3))
                self.assertEqual(self.conn.request.call_count, 2)
        self.sleep.assert_not_called()

    def test_redirects_and_permanent_errors_are_not_followed_or_retried(self):
        for status in (301, 302, 303, 307, 308, 400, 401, 403, 413, 422, 206):
            with self.subTest(status=status):
                self.conn.request.reset_mock()
                self.queued(Reply(KEY.encode(), status=status, Location="https://elsewhere.invalid"))
                with self.assertRaisesRegex(boses.BosesError, str(status)) as exc:
                    self.client.speak("Kumusta?")
                self.assertNotIn(KEY, str(exc.exception))
                self.conn.request.assert_called_once()
                self.assertEqual(self.conn.request.call_args.args[1], "/v1/audio/speech")
        self.sleep.assert_not_called()

    def test_retry_after_seconds_and_http_date(self):
        self.queued(Reply(status=429, **{"Retry-After": "2"}),
                    Reply(status=503, **{"Retry-After": formatdate(104, usegmt=True)}), Reply(wav()))
        with patch.object(boses.time, "time", return_value=100):
            self.assertEqual(self.client.speak("Tinig."), wav())
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [2, 4])
        self.assertEqual(self.posted_text(), ["Tinig."] * 3)

    def test_retries_bounded_even_for_broken_or_huge_retry_after(self):
        self.queued(*(Reply(status=429, **{"Retry-After": "bad date"}) for _ in range(3)))
        with self.assertRaisesRegex(boses.BosesError, "429"):
            self.client.speak("Tinig.")
        self.assertEqual(self.conn.request.call_count, 3)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [1, 2])
        self.sleep.reset_mock()
        self.queued(Reply(status=503, **{"Retry-After": "999999"}))
        with self.assertRaisesRegex(boses.BosesError, "Retry-After"):
            self.client.speak("Tinig.")
        self.sleep.assert_not_called()

    def test_connect_timeout_can_retry_before_sending_but_not_after_sending_speech(self):
        self.conn.connect.side_effect = [TimeoutError(), None]
        self.queued(Reply(wav()))
        self.assertEqual(self.client.speak("Tinig."), wav())
        self.conn.request.assert_called_once()
        self.sleep.assert_called_once()
        self.conn.connect.side_effect = None
        self.sleep.reset_mock()
        self.queued(TimeoutError())
        with self.assertRaisesRegex(boses.BosesError, "timed out"):
            self.client.speak("Tinig.")
        self.sleep.assert_not_called()

    def test_preflight_fetches_fresh_health_and_models_without_rendering(self):
        healthy = {"ok": True, "engines": {"tts_fil": {"state": "ready"}}}
        def models(voices):
            return metadata({"data": [{"id": "other"}, {"id": "halohalo/tts-fil", "voices": voices}]})

        self.queued(TimeoutError(), metadata(healthy), models(["FIL_0078"]),
                    metadata(healthy), models([{"id": "FIL_0078"}]))
        for _ in range(2):
            self.assertEqual(self.client.check(), {"ok": True, "model": "halohalo/tts-fil", "voice": "FIL_0078"})
        calls = self.conn.request.call_args_list
        self.assertEqual([c.args for c in calls], [("GET", "/healthz"), ("GET", "/healthz"),
                         ("GET", "/v1/models"), ("GET", "/healthz"), ("GET", "/v1/models")])
        for c in calls:
            self.assertEqual(c.kwargs["headers"], {} if c.args[1] == "/healthz" else {"Authorization": f"Bearer {KEY}"})
            self.assertIsNone(c.kwargs["body"])

    def test_preflight_rejects_bad_health_model_list_and_missing_model(self):
        for replies in (
            [metadata({"ok": False})], [metadata({"ok": "true"})], [Reply(b"broken")],
            [metadata({"ok": True}), metadata([])],
            [metadata({"ok": True}), metadata({"data": [{"id": "another-model"}]})],
            [metadata({"ok": True}), metadata({"data": [{"id": "halohalo/tts-fil"}]})],
            [metadata({"ok": True}), metadata({"data": [
                {"id": "halohalo/tts-hil", "voices": ["FIL_0078"]},
                {"id": "halohalo/tts-fil", "voices": ["FIL_0084"]},
            ]})],
            [metadata({"ok": True}), Reply(b"broken")], [metadata({"ok": True}), Reply(status=403)],
        ):
            with self.subTest(count=len(replies)):
                self.queued(*replies)
                with self.assertRaises(boses.BosesError):
                    self.client.check()


if __name__ == "__main__":
    unittest.main()
