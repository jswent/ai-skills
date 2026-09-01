import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli.errors import CliError  # noqa: E402
from smapply_cli import payloads  # noqa: E402
from smapply_cli.payloads import encode_multipart_file  # noqa: E402


class PayloadTests(unittest.TestCase):
    def test_named_multipart_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "answer.txt"
            path.write_bytes(b"hello")
            body, content_type, source = encode_multipart_file("question_12=" + str(path))
        self.assertTrue(content_type.startswith("multipart/form-data; boundary="))
        self.assertIn(b'name="question_12"', body)
        self.assertIn(b'filename="answer.txt"', body)
        self.assertIn(b"Content-Type: text/plain", body)
        self.assertIn(b"hello", body)
        self.assertEqual(source["source_file_bytes"], 5)
        self.assertEqual(len(source["source_file_sha256"]), 64)

    def test_multipart_encoding_is_deterministic_for_dry_run_comparison(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "answer.txt"
            path.write_bytes(b"same input")
            first = encode_multipart_file("file=" + str(path))
            second = encode_multipart_file("file=" + str(path))
        self.assertEqual(first, second)

    def test_multipart_requires_field_equals_path(self):
        with self.assertRaises(CliError):
            encode_multipart_file("missing-separator")

    def test_buffered_file_limit_is_checked_before_reading(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "upload.bin"
            path.write_bytes(b"1234")
            with mock.patch.object(payloads, "MAX_BUFFERED_FILE_BYTES", 3):
                with self.assertRaises(CliError) as caught:
                    payloads.read_body_file(path)
        self.assertEqual(caught.exception.payload["error"]["code"], "file_too_large")


if __name__ == "__main__":
    unittest.main()
