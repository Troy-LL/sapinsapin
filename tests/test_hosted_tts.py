import json
import unittest
from io import BytesIO
from unittest.mock import patch

from diin.voice.hosted import (
    HostedTtsError,
    extract_http_error_message,
    synthesize_hosted,
)


class HostedTtsTests(unittest.TestCase):
    def test_extract_openai_style_error(self):
        body = json.dumps({"error": {"message": "Invalid voice", "type": "invalid_request_error"}}).encode()
        err = unittest.mock.Mock()
        err.code = 400
        err.reason = "Bad Request"
        err.read = lambda: body
        self.assertEqual(extract_http_error_message(err), "Invalid voice")

    def test_missing_api_key(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(HostedTtsError) as ctx:
                synthesize_hosted("Kumusta.", voice="FIL_0084")
        self.assertIn("SAPIN_API_KEY", ctx.exception.message)

    def test_input_length_guard(self):
        with patch.dict("os.environ", {"SAPIN_API_KEY": "test-key"}):
            with self.assertRaises(HostedTtsError) as ctx:
                synthesize_hosted("x" * 451, voice="FIL_0084")
        self.assertIn("450", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()