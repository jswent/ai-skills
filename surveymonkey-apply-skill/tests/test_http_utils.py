import sys
import unittest
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli.http_utils import NoRedirectHandler  # noqa: E402


class HttpUtilsTests(unittest.TestCase):
    def test_redirect_handler_never_constructs_followup_request(self):
        handler = NoRedirectHandler()
        request = urllib.request.Request(
            "https://tenant.smapply.io/api/programs/",
            headers={"Authorization": "Bearer secret"},
        )
        redirected = handler.redirect_request(
            request,
            None,
            302,
            "Found",
            {"Location": "https://evil.example/collect"},
            "https://evil.example/collect",
        )
        self.assertIsNone(redirected)


if __name__ == "__main__":
    unittest.main()
