import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli import config  # noqa: E402
from smapply_cli.config import Profile  # noqa: E402
from smapply_cli.errors import CliError  # noqa: E402


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.tokens = Path(self.temp.name) / "tokens"
        self.patch_tokens = mock.patch.object(config, "TOKENS_DIR", self.tokens)
        self.patch_tokens.start()
        self.addCleanup(self.patch_tokens.stop)
        self.env_patch = mock.patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def profile(self, **changes):
        values = {
            "name": "default",
            "server": "https://tenant.smapply.io",
            "access_token": "access-secret",
            "refresh_token": "refresh-secret",
            "client_id": "client-id",
            "client_secret": "client-secret",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }
        values.update(changes)
        return Profile(**values)

    def test_save_load_and_public_output_hide_secrets(self):
        config.save_profile(self.profile())
        loaded = config.load_profile()
        self.assertEqual(loaded.access_token, "access-secret")
        public = json.dumps(loaded.public())
        self.assertNotIn("access-secret", public)
        self.assertNotIn("refresh-secret", public)
        mode = stat.S_IMODE((self.tokens / "default.json").stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_environment_profile_is_explicit_and_never_overrides_stored_profile(self):
        config.save_profile(self.profile(access_token="file-token"))
        with mock.patch.dict(
            os.environ,
            {
                "SMAPPLY_SERVER": "https://other.smapply.io",
                "SMAPPLY_ACCESS_TOKEN": "env-token",
            },
        ):
            loaded = config.load_profile()
            environment = config.load_profile("environment")
        self.assertEqual(loaded.source, "file")
        self.assertEqual(loaded.server, "https://tenant.smapply.io")
        self.assertEqual(loaded.access_token, "file-token")
        self.assertEqual(environment.source, "environment")
        self.assertEqual(environment.server, "https://other.smapply.io")
        self.assertEqual(environment.access_token, "env-token")

    def test_environment_profile_name_is_reserved_for_stored_profiles(self):
        with self.assertRaises(CliError):
            config.save_profile(self.profile(name="environment"))

    def test_configure_refuses_silent_profile_replacement_before_prompting(self):
        config.save_profile(self.profile())
        with self.assertRaises(CliError) as caught:
            config.configure_profile("default", "https://other.smapply.io")
        self.assertEqual(caught.exception.payload["error"]["code"], "profile_exists")

    def test_server_rejects_insecure_or_path_urls(self):
        for value in (
            "http://tenant.smapply.io",
            "https://tenant.smapply.io/path",
            "https://tenant:abc",
            "https://tenant:99999",
            "https://:443",
            "https://tenant:",
            "https://[bad",
        ):
            with self.subTest(value=value), self.assertRaises(CliError):
                config.normalize_server(value)

    def test_refresh_lock_is_exclusive(self):
        with config.profile_mutation_lock("default"):
            with self.assertRaises(CliError):
                with config.profile_mutation_lock("default"):
                    pass
        with config.profile_mutation_lock("default"):
            pass

    def test_profile_replace_fsyncs_file_and_tokens_directory(self):
        calls = []
        real_fsync = os.fsync

        def recording_fsync(fd):
            calls.append(fd)
            return real_fsync(fd)

        with mock.patch("smapply_cli.config.os.fsync", side_effect=recording_fsync):
            config.save_profile(self.profile())
        self.assertGreaterEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
