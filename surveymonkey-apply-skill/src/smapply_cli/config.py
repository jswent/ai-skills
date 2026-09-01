"""Local profiles and credential-safe configuration."""

import getpass
import errno
import json
import os
import re
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .errors import CliError


PROFILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ENV_KEYS = {
    "server": "SMAPPLY_SERVER",
    "access_token": "SMAPPLY_ACCESS_TOKEN",
    "refresh_token": "SMAPPLY_REFRESH_TOKEN",
    "client_id": "SMAPPLY_CLIENT_ID",
    "client_secret": "SMAPPLY_CLIENT_SECRET",
}
ENV_PROFILE_NAME = "environment"


def _find_skill_dir():
    candidates = [Path(sys.argv[0]).resolve().parent, Path(__file__).resolve().parent]
    for candidate in candidates:
        probe = candidate
        while probe.parent != probe:
            if (probe / "SKILL.md").exists():
                return probe
            probe = probe.parent
    return candidates[0]


SKILL_DIR = _find_skill_dir()
TOKENS_DIR = SKILL_DIR / "tokens"


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def validate_profile_name(name):
    if not PROFILE_RE.fullmatch(name):
        raise CliError(
            "Invalid profile name",
            code="invalid_profile",
            details={"allowed": "1-64 letters, digits, dots, underscores, or hyphens"},
        )
    return name


def validate_stored_profile_name(name):
    validate_profile_name(name)
    if name == ENV_PROFILE_NAME:
        raise CliError(
            "The profile name 'environment' is reserved for SMAPPLY_* credentials",
            code="invalid_profile",
        )
    return name


def normalize_server(value):
    raw = value.strip().rstrip("/")
    try:
        parts = urlsplit(raw)
        hostname = parts.hostname
        port = parts.port
    except (TypeError, ValueError) as exc:
        raise CliError(
            "SurveyMonkey Apply server is not a valid HTTPS origin",
            code="invalid_server",
            details={"reason": str(exc)},
        )
    if parts.scheme.lower() != "https" or not parts.netloc:
        raise CliError(
            "SurveyMonkey Apply server must be an HTTPS origin",
            code="invalid_server",
            details={"example": "https://example.smapply.io"},
        )
    if parts.username or parts.password or parts.query or parts.fragment:
        raise CliError(
            "Server URL cannot contain credentials, a query, or a fragment",
            code="invalid_server",
        )
    if (
        not hostname
        or any(char.isspace() or ord(char) < 32 for char in hostname)
        or port is not None and not 1 <= port <= 65535
        or parts.netloc.endswith(":")
    ):
        raise CliError(
            "SurveyMonkey Apply server has an invalid host or port",
            code="invalid_server",
        )
    path = parts.path.rstrip("/")
    if path:
        raise CliError(
            "SurveyMonkey Apply server must be a tenant origin without a path",
            code="invalid_server",
            details={"example": "https://example.smapply.io"},
        )
    return urlunsplit(("https", parts.netloc.lower(), "", "", ""))


@dataclass(frozen=True)
class Profile:
    name: str
    server: str
    access_token: str
    refresh_token: str = ""
    client_id: str = ""
    client_secret: str = ""
    created_at: str = ""
    updated_at: str = ""
    source: str = "file"

    @property
    def can_refresh(self):
        return all((self.refresh_token, self.client_id, self.client_secret))

    def public(self):
        return {
            "name": self.name,
            "server": self.server,
            "source": self.source,
            "refresh_configured": self.can_refresh,
            "created_at": self.created_at or None,
            "updated_at": self.updated_at or None,
        }

    def stored(self):
        return {
            "name": self.name,
            "server": self.server,
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _profile_path(name):
    return TOKENS_DIR / (validate_stored_profile_name(name) + ".json")


@contextmanager
def profile_mutation_lock(name):
    """Serialize configure/remove/refresh/revoke operations for one profile."""
    _ensure_tokens_dir()
    lock_path = TOKENS_DIR / ("." + validate_profile_name(name) + ".mutation.lock")
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise CliError(
            "Another credential mutation is already in progress for this profile",
            code="profile_locked",
            details={
                "profile": name,
                "next": (
                    "Wait for it to finish; remove a stale lock only after verifying no "
                    "configure, remove, refresh, or revocation is running"
                ),
            },
        )
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write("pid=%s time=%s\n" % (os.getpid(), utc_now()))
        yield
    finally:
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


# Retain the earlier internal name for callers importing this development module.
profile_refresh_lock = profile_mutation_lock


def _ensure_tokens_dir():
    if TOKENS_DIR.exists() and TOKENS_DIR.is_symlink():
        raise CliError("Refusing to use a symlinked tokens directory", code="unsafe_state")
    TOKENS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(TOKENS_DIR, 0o700)
    except OSError:
        pass


def _fsync_tokens_dir():
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        fd = os.open(str(TOKENS_DIR), flags)
    except OSError as exc:
        if exc.errno in (errno.EINVAL, errno.ENOTSUP):
            return
        raise
    try:
        try:
            os.fsync(fd)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                raise
    finally:
        os.close(fd)


def save_profile(profile):
    _ensure_tokens_dir()
    path = _profile_path(profile.name)
    fd, temp_name = tempfile.mkstemp(prefix=".profile-", dir=str(TOKENS_DIR))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump(profile.stored(), handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
        _fsync_tokens_dir()
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def _profile_from_mapping(name, value, source="file"):
    try:
        server = normalize_server(str(value["server"]))
        access_token = str(value["access_token"])
    except (KeyError, TypeError, ValueError) as exc:
        raise CliError(
            "Profile is missing required fields",
            code="invalid_profile",
            details={"profile": name, "reason": str(exc)},
        )
    if not access_token:
        raise CliError(
            "Profile has an empty access token",
            code="invalid_profile",
            details={"profile": name},
        )
    return Profile(
        name=name,
        server=server,
        access_token=access_token,
        refresh_token=str(value.get("refresh_token", "")),
        client_id=str(value.get("client_id", "")),
        client_secret=str(value.get("client_secret", "")),
        created_at=str(value.get("created_at", "")),
        updated_at=str(value.get("updated_at", "")),
        source=source,
    )


def _environment_profile(name):
    values = {key: os.environ.get(env_name, "") for key, env_name in ENV_KEYS.items()}
    if not values["server"] and not values["access_token"]:
        return None
    if not values["server"] or not values["access_token"]:
        raise CliError(
            "Environment authentication requires SMAPPLY_SERVER and SMAPPLY_ACCESS_TOKEN",
            code="invalid_environment",
        )
    values["created_at"] = ""
    values["updated_at"] = ""
    return _profile_from_mapping(name, values, source="environment")


def load_profile(name="default"):
    validate_profile_name(name)
    if name == ENV_PROFILE_NAME:
        environment = _environment_profile(ENV_PROFILE_NAME)
        if environment is None:
            raise CliError(
                "Environment credentials are not configured",
                code="profile_not_found",
                details={
                    "profile": ENV_PROFILE_NAME,
                    "next": "Set SMAPPLY_SERVER and SMAPPLY_ACCESS_TOKEN together",
                },
            )
        return environment
    path = _profile_path(name)
    if not path.exists():
        raise CliError(
            "SurveyMonkey Apply profile is not configured",
            code="profile_not_found",
            details={
                "profile": name,
                "next": (
                    "Run configure interactively, or select --profile environment after "
                    "setting SMAPPLY_SERVER and SMAPPLY_ACCESS_TOKEN"
                ),
            },
        )
    try:
        value = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise CliError(
            "Could not load SurveyMonkey Apply profile",
            code="invalid_profile",
            details={"profile": name, "reason": str(exc)},
        )
    return _profile_from_mapping(name, value)


def list_profiles():
    result = []
    environment = _environment_profile(ENV_PROFILE_NAME)
    if environment is not None:
        result.append(environment.public())
    if TOKENS_DIR.exists() and not TOKENS_DIR.is_symlink():
        for path in sorted(TOKENS_DIR.glob("*.json")):
            name = path.stem
            try:
                value = json.loads(path.read_text())
                result.append(_profile_from_mapping(name, value).public())
            except (CliError, OSError, json.JSONDecodeError):
                result.append({"name": name, "source": "file", "invalid": True})
    return result


def configure_profile(name, server, replace_existing=False):
    validate_stored_profile_name(name)
    normalized = normalize_server(server)
    path = _profile_path(name)
    if path.exists() and not replace_existing:
        raise CliError(
            "Stored profile already exists",
            code="profile_exists",
            details={
                "profile": name,
                "next": (
                    "Choose another profile name, or rerun with --replace only after "
                    "confirming the existing rotating credentials may be discarded"
                ),
            },
        )
    if not sys.stdin.isatty():
        raise CliError(
            "configure must be run by the user in an interactive terminal",
            code="interactive_required",
            details={"reason": "Secrets are never accepted as command arguments"},
        )
    access_token = getpass.getpass("Access token: ").strip()
    refresh_token = getpass.getpass("Refresh token (optional): ").strip()
    client_id = getpass.getpass("Client ID (optional): ").strip()
    client_secret = getpass.getpass("Client secret (optional): ").strip()
    if not access_token:
        raise CliError("Access token is required", code="invalid_profile")
    refresh_values = (refresh_token, client_id, client_secret)
    if any(refresh_values) and not all(refresh_values):
        raise CliError(
            "Refresh token, client ID, and client secret must be supplied together",
            code="invalid_profile",
        )
    now = utc_now()
    existing_created = now
    if path.exists():
        try:
            existing_created = str(json.loads(path.read_text()).get("created_at") or now)
        except (OSError, json.JSONDecodeError):
            pass
    profile = Profile(
        name=name,
        server=normalized,
        access_token=access_token,
        refresh_token=refresh_token,
        client_id=client_id,
        client_secret=client_secret,
        created_at=existing_created,
        updated_at=now,
    )
    save_profile(profile)
    return profile.public()


def update_tokens(profile, access_token, refresh_token):
    if profile.source != "file":
        raise CliError(
            "Refreshed environment credentials cannot be written back automatically",
            code="environment_read_only",
            details={"next": "Update SMAPPLY_ACCESS_TOKEN and SMAPPLY_REFRESH_TOKEN"},
        )
    updated = replace(
        profile,
        access_token=access_token,
        refresh_token=refresh_token,
        updated_at=utc_now(),
    )
    save_profile(updated)
    return updated


def remove_profile(name):
    path = _profile_path(name)
    if not path.exists():
        raise CliError(
            "Profile does not exist",
            code="profile_not_found",
            details={"profile": name},
        )
    path.unlink()
    _fsync_tokens_dir()
    return {"name": name, "removed": True}
