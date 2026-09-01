"""Explicit OAuth token refresh with rotation-safe persistence."""

import json
import http.client
import math
import socket
import urllib.error
import urllib.parse
import urllib.request

from .config import update_tokens
from .errors import ApiError, CliError
from .http_utils import strict_urlopen


MAX_TOKEN_RESPONSE_BYTES = 1024 * 1024
MAX_REVOKE_RESPONSE_BYTES = 64 * 1024


class _AuthResponseTooLarge(Exception):
    def __init__(self, limit):
        self.limit = limit


def _read_bounded(response, limit):
    value = response.read(limit + 1)
    if len(value) > limit:
        raise _AuthResponseTooLarge(limit)
    return value


def _reject_nonstandard_json_constant(value):
    raise ValueError("non-standard JSON numeric constant: %s" % value)


def _parse_finite_json_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("JSON number is outside the finite float range: %s" % value)
    return result


def _validate_timeout(timeout):
    if not math.isfinite(timeout) or timeout <= 0 or timeout > 300.0:
        raise CliError(
            "Authentication timeout must be greater than 0 and at most 300 seconds",
            code="invalid_timeout",
        )


def refresh_profile(profile, *, timeout=30.0, opener=None):
    _validate_timeout(timeout)
    if profile.source != "file":
        raise CliError(
            "Environment credentials cannot be refreshed safely by this command",
            code="environment_read_only",
            details={
                "next": "Refresh outside the skill and update SMAPPLY_ACCESS_TOKEN and SMAPPLY_REFRESH_TOKEN"
            },
        )
    if not profile.can_refresh:
        raise CliError(
            "Profile does not contain refresh credentials",
            code="refresh_not_configured",
            details={"profile": profile.name},
        )
    opener = opener or strict_urlopen
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "client_id": profile.client_id,
            "client_secret": profile.client_secret,
            "refresh_token": profile.refresh_token,
        }
    ).encode("ascii")
    request = urllib.request.Request(
        profile.server.rstrip("/") + "/api/o/token/",
        data=body,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "surveymonkey-apply-skill/1.0",
        },
        method="POST",
    )
    try:
        with opener(request, timeout=timeout) as response:
            status = int(response.status)
            raw = _read_bounded(response, MAX_TOKEN_RESPONSE_BYTES)
    except _AuthResponseTooLarge as exc:
        raise ApiError(
            "Token endpoint response exceeded the safe size limit",
            status=status,
            details={
                "profile": profile.name,
                "max_bytes": exc.limit,
                "outcome_unknown": True,
                "next": (
                    "Do not retry: token rotation may already have occurred. "
                    "Inspect the Apply integration settings."
                ),
            },
        )
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        details = {
            "profile": profile.name,
            "next": "Check the integration settings; do not expose refresh credentials",
        }
        if status >= 500:
            details.update(
                {
                    "outcome_unknown": True,
                    "next": (
                        "Do not retry: an intermediary error may have followed token "
                        "rotation. Inspect the Apply integration settings."
                    ),
                }
            )
        raise ApiError(
            "SurveyMonkey Apply rejected the token refresh",
            status=status,
            details=details,
        )
    except (
        urllib.error.URLError,
        TimeoutError,
        socket.timeout,
        http.client.HTTPException,
        ConnectionError,
        OSError,
    ) as exc:
        raise ApiError(
            "Token refresh ended without a response",
            details={
                "profile": profile.name,
                "reason": str(getattr(exc, "reason", exc)),
                "outcome_unknown": True,
                "next": (
                    "Do not blind-retry: the refresh token may have rotated. "
                    "Inspect the Apply integration settings first."
                ),
            },
        )
    try:
        data = json.loads(
            raw.decode("utf-8"),
            parse_constant=_reject_nonstandard_json_constant,
            parse_float=_parse_finite_json_float,
        )
        if not isinstance(data, dict):
            raise ValueError("token response must be a JSON object")
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise ApiError(
            "Token endpoint returned an invalid JSON response",
            status=status,
            details={
                "profile": profile.name,
                "outcome_unknown": True,
                "next": (
                    "Do not retry: the old refresh token may already be invalid. "
                    "Inspect the Apply integration settings."
                ),
            },
        )
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    if (
        not isinstance(access_token, str)
        or not access_token
        or not isinstance(refresh_token, str)
        or not refresh_token
    ):
        raise ApiError(
            "Token endpoint response did not include both rotated tokens",
            status=status,
            details={
                "profile": profile.name,
                "outcome_unknown": True,
                "next": (
                    "Do not retry: token rotation may already have occurred. "
                    "Inspect the Apply integration settings."
                ),
            },
        )
    try:
        updated = update_tokens(profile, access_token, refresh_token)
    except (CliError, OSError) as exc:
        raise ApiError(
            "Rotated tokens were received but could not be persisted locally",
            status=status,
            details={
                "profile": profile.name,
                "remote_refresh_succeeded": True,
                "local_persistence_failed": True,
                "reason": str(exc),
                "next": (
                    "Do not retry or use the old refresh token. Recover/reconfigure "
                    "credentials through the Apply integration settings."
                ),
            },
        )
    return {
        "profile": updated.name,
        "server": updated.server,
        "refreshed": True,
        "token_type": data.get("token_type"),
        "expires_in": data.get("expires_in"),
        "updated_at": updated.updated_at,
    }


def revoke_profile_token(profile, token_kind, *, timeout=30.0, opener=None):
    _validate_timeout(timeout)
    if not profile.client_id or not profile.client_secret:
        raise CliError(
            "Profile does not contain the client credentials required for revocation",
            code="revoke_not_configured",
            details={"profile": profile.name},
        )
    if token_kind not in ("access", "refresh"):
        raise CliError("Token kind must be access or refresh", code="invalid_token_kind")
    token = profile.access_token if token_kind == "access" else profile.refresh_token
    if not token:
        raise CliError(
            "Selected token is not present in the profile",
            code="revoke_not_configured",
            details={"profile": profile.name, "token_kind": token_kind},
        )
    opener = opener or strict_urlopen
    body = urllib.parse.urlencode(
        {
            "client_id": profile.client_id,
            "client_secret": profile.client_secret,
            "token": token,
        }
    ).encode("ascii")
    request = urllib.request.Request(
        profile.server.rstrip("/") + "/api/o/revoke_token/",
        data=body,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "surveymonkey-apply-skill/1.0",
        },
        method="POST",
    )
    try:
        with opener(request, timeout=timeout) as response:
            status = int(response.status)
            _read_bounded(response, MAX_REVOKE_RESPONSE_BYTES)
    except _AuthResponseTooLarge as exc:
        raise ApiError(
            "Token revocation response exceeded the safe size limit",
            status=status,
            details={
                "profile": profile.name,
                "token_kind": token_kind,
                "max_bytes": exc.limit,
                "outcome_unknown": True,
                "next": (
                    "Do not retry: revocation may already have succeeded. "
                    "Inspect the Apply integration settings."
                ),
            },
        )
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        details = {"profile": profile.name, "token_kind": token_kind}
        if status >= 500:
            details.update(
                {
                    "outcome_unknown": True,
                    "next": (
                        "Do not retry: an intermediary error may have followed successful "
                        "revocation. Inspect the Apply integration settings."
                    ),
                }
            )
        raise ApiError(
            "SurveyMonkey Apply rejected token revocation",
            status=status,
            details=details,
        )
    except (
        urllib.error.URLError,
        TimeoutError,
        socket.timeout,
        http.client.HTTPException,
        ConnectionError,
        OSError,
    ) as exc:
        raise ApiError(
            "Token revocation ended without a response",
            details={
                "profile": profile.name,
                "token_kind": token_kind,
                "reason": str(getattr(exc, "reason", exc)),
                "outcome_unknown": True,
                "next": "Inspect the Apply integration settings before retrying",
            },
        )
    return {
        "profile": profile.name,
        "server": profile.server,
        "revoked": token_kind,
        "status": status,
        "local_profile_retained": True,
        "next": "Remove or reconfigure the local profile if these credentials will not be reused",
    }
