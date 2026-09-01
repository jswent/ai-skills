import json
import http.client
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli import config  # noqa: E402
from smapply_cli.auth import refresh_profile, revoke_profile_token  # noqa: E402
from smapply_cli.config import Profile  # noqa: E402
from smapply_cli.errors import CliError  # noqa: E402


class FakeResponse:
    status = 200
    headers = {"Content-Type": "application/json"}

    def read(self, size=-1):
        value = json.dumps(
            {
                "access_token": "new-access",
                "refresh_token": "new-refresh",
                "token_type": "Bearer",
                "expires_in": 7200,
            }
        ).encode()
        return value if size is None or size < 0 else value[:size]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class EmptyResponse:
    status = 204
    headers = {}

    def read(self, size=-1):
        return b""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class BrokenBodyResponse(EmptyResponse):
    status = 200

    def read(self, size=-1):
        raise http.client.IncompleteRead(b"partial", 100)


class InvalidJsonResponse(EmptyResponse):
    status = 200

    def read(self, size=-1):
        return b"not-json"


class OversizedResponse(EmptyResponse):
    status = 200

    def read(self, size=-1):
        return b"x" * size


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.tokens = Path(self.temp.name) / "tokens"
        patcher = mock.patch.object(config, "TOKENS_DIR", self.tokens)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def profile(self, source="file"):
        return Profile(
            name="default",
            server="https://tenant.smapply.io",
            access_token="old-access",
            refresh_token="old-refresh",
            client_id="client",
            client_secret="secret",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
            source=source,
        )

    def test_refresh_atomically_persists_both_rotated_tokens(self):
        config.save_profile(self.profile())
        seen = []

        def opener(request, timeout):
            seen.append(request)
            return FakeResponse()

        public = refresh_profile(self.profile(), opener=opener)
        stored = config.load_profile()
        self.assertEqual(stored.access_token, "new-access")
        self.assertEqual(stored.refresh_token, "new-refresh")
        self.assertNotIn("new-access", json.dumps(public))
        self.assertNotIn("old-refresh", seen[0].full_url)

    def test_environment_refresh_is_refused_before_network(self):
        called = []
        with self.assertRaises(CliError):
            refresh_profile(
                self.profile(source="environment"),
                opener=lambda *_args, **_kwargs: called.append(True),
            )
        self.assertEqual(called, [])

    def test_revoke_uses_form_body_and_never_returns_token(self):
        seen = []

        def opener(request, timeout):
            seen.append(request)
            return EmptyResponse()

        public = revoke_profile_token(self.profile(), "refresh", opener=opener)
        body = seen[0].data.decode("ascii")
        self.assertIn("token=old-refresh", body)
        self.assertNotIn("old-refresh", seen[0].full_url)
        self.assertNotIn("old-refresh", json.dumps(public))
        self.assertEqual(public["status"], 204)

    def test_refresh_incomplete_body_is_ambiguous_and_never_retried(self):
        called = []

        def opener(request, timeout):
            called.append(True)
            return BrokenBodyResponse()

        from smapply_cli.errors import ApiError

        with self.assertRaises(ApiError) as caught:
            refresh_profile(self.profile(), opener=opener)
        details = caught.exception.payload["error"]["details"]
        self.assertTrue(details["outcome_unknown"])
        self.assertEqual(called, [True])

    def test_refresh_invalid_200_body_warns_rotation_may_have_happened(self):
        from smapply_cli.errors import ApiError

        with self.assertRaises(ApiError) as caught:
            refresh_profile(self.profile(), opener=lambda *_args, **_kwargs: InvalidJsonResponse())
        details = caught.exception.payload["error"]["details"]
        self.assertTrue(details["outcome_unknown"])
        self.assertIn("Do not retry", details["next"])

    def test_refresh_oversized_200_body_is_ambiguous(self):
        from smapply_cli.errors import ApiError

        with self.assertRaises(ApiError) as caught:
            refresh_profile(
                self.profile(), opener=lambda *_args, **_kwargs: OversizedResponse()
            )
        details = caught.exception.payload["error"]["details"]
        self.assertTrue(details["outcome_unknown"])
        self.assertIn("Do not retry", details["next"])

    def test_refresh_nonfinite_metadata_never_persists_or_crashes(self):
        from smapply_cli.errors import ApiError

        class NonfiniteResponse(FakeResponse):
            def read(self, size=-1):
                return (
                    b'{"access_token":"new-access","refresh_token":"new-refresh",'
                    b'"expires_in":1e400}'
                )

        with self.assertRaises(ApiError) as caught:
            refresh_profile(
                self.profile(), opener=lambda *_args, **_kwargs: NonfiniteResponse()
            )
        self.assertTrue(caught.exception.payload["error"]["details"]["outcome_unknown"])

    def test_refresh_persistence_failure_never_exposes_or_retries_tokens(self):
        from smapply_cli.errors import ApiError

        with mock.patch("smapply_cli.auth.update_tokens", side_effect=OSError("disk full")):
            with self.assertRaises(ApiError) as caught:
                refresh_profile(self.profile(), opener=lambda *_args, **_kwargs: FakeResponse())
        details = caught.exception.payload["error"]["details"]
        self.assertTrue(details["remote_refresh_succeeded"])
        self.assertTrue(details["local_persistence_failed"])
        self.assertNotIn("new-access", json.dumps(caught.exception.payload))

    def test_auth_timeout_is_finite_and_bounded_before_network(self):
        called = []
        for timeout in (float("nan"), float("inf"), 0, 301):
            with self.subTest(timeout=timeout), self.assertRaises(CliError):
                refresh_profile(
                    self.profile(),
                    timeout=timeout,
                    opener=lambda *_args, **_kwargs: called.append(True),
                )
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
