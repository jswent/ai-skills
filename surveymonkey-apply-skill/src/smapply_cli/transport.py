"""HTTPS transport, bounded safe retries, and pagination."""

import hashlib
import http.client
import json
import math
import os
import socket
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from .errors import ApiError, CliError
from .http_utils import strict_urlopen
from .spec import normalize_api_path


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
RETRYABLE_STATUSES = {429, 502, 503, 504}
MAX_ERROR_BODY = 8192
_MISSING_JSON_BODY = object()
MAX_TIMEOUT_SECONDS = 300.0
MAX_SAFE_RETRIES = 5
MAX_PAGES = 1000
MAX_BUFFERED_RESPONSE_BYTES = 64 * 1024 * 1024
MAX_PAGINATED_RESPONSE_BYTES = 32 * 1024 * 1024
MAX_PAGINATED_RESULTS = 50000
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024 * 1024
MAX_ENCODED_QUERY_BYTES = 32 * 1024
READ_CHUNK_BYTES = 64 * 1024
MAX_JSON_DEPTH = 100
MAX_JSON_INTEGER_DIGITS = 1000


class _ResponseTooLarge(Exception):
    def __init__(self, bytes_read):
        self.bytes_read = bytes_read


def _reject_nonstandard_json_constant(value):
    raise ValueError("non-standard JSON numeric constant: %s" % value)


def _parse_finite_json_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("JSON number is outside the finite float range: %s" % value)
    return result


def _parse_bounded_json_int(value):
    if len(value.lstrip("-")) > MAX_JSON_INTEGER_DIGITS:
        raise ValueError("JSON integer exceeds %s digits" % MAX_JSON_INTEGER_DIGITS)
    return int(value)


def _validate_json_depth(value):
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, dict):
            if depth >= MAX_JSON_DEPTH and item:
                raise ValueError("JSON nesting exceeds %s levels" % MAX_JSON_DEPTH)
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            if depth >= MAX_JSON_DEPTH and item:
                raise ValueError("JSON nesting exceeds %s levels" % MAX_JSON_DEPTH)
            stack.extend((child, depth + 1) for child in item)


def _read_bounded_response(response, limit=MAX_BUFFERED_RESPONSE_BYTES):
    chunks = []
    total = 0
    while True:
        chunk = response.read(READ_CHUNK_BYTES)
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > limit:
            raise _ResponseTooLarge(total)
        chunks.append(chunk)


@dataclass
class ApiResponse:
    status: int
    method: str
    path: str
    headers: dict
    body: bytes

    @property
    def content_type(self):
        return self.headers.get("content-type", "").split(";", 1)[0].strip().lower()

    def json(self):
        try:
            value = json.loads(
                self.body.decode("utf-8"),
                parse_constant=_reject_nonstandard_json_constant,
                parse_float=_parse_finite_json_float,
                parse_int=_parse_bounded_json_int,
            )
            _validate_json_depth(value)
            return value
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValueError,
            RecursionError,
        ) as exc:
            raise CliError(
                "API response was not valid JSON",
                code="invalid_response",
                details={
                    "status": self.status,
                    "content_type": self.content_type or None,
                    "reason": str(exc),
                },
            )


def _headers_dict(headers):
    return {str(key).lower(): str(value) for key, value in headers.items()}


def _retry_delay(headers, attempt):
    value = headers.get("retry-after")
    if value:
        try:
            delay = float(value)
            if math.isfinite(delay):
                return min(60.0, max(0.0, delay))
        except ValueError:
            pass
        try:
            target = parsedate_to_datetime(value)
            if target.tzinfo is None:
                target = target.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            return min(60.0, max(0.0, (target - now).total_seconds()))
        except Exception:
            pass
    return min(8.0, float(2 ** attempt))


def _safe_error_text(body):
    if not body:
        return None
    text = body[:MAX_ERROR_BODY].decode("utf-8", errors="replace")
    return text + ("…" if len(body) > MAX_ERROR_BODY else "")


def _validate_header_values(headers):
    for name, value in headers.items():
        text = str(value)
        has_control = any(
            (ord(char) < 32 and char != "\t") or ord(char) == 127
            for char in text
        )
        try:
            text.encode("latin-1")
        except UnicodeEncodeError:
            has_control = True
        if has_control or len(text) > 8192:
            raise CliError(
                "Invalid HTTP header value",
                code="invalid_header",
                details={"header": name},
            )


class ApiClient:
    def __init__(
        self,
        profile,
        *,
        timeout=30.0,
        retries=2,
        opener=None,
        sleeper=None,
    ):
        if not math.isfinite(timeout) or timeout <= 0 or timeout > MAX_TIMEOUT_SECONDS:
            raise CliError(
                "Request timeout must be greater than 0 and at most 300 seconds",
                code="invalid_timeout",
            )
        if retries < 0 or retries > MAX_SAFE_RETRIES:
            raise CliError(
                "Safe retries must be between 0 and 5",
                code="invalid_retries",
            )
        self.profile = profile
        self.timeout = timeout
        self.retries = retries
        self.opener = opener or strict_urlopen
        self.sleeper = sleeper or time.sleep
        server_parts = urllib.parse.urlsplit(profile.server)
        self._origin = (server_parts.scheme.lower(), server_parts.netloc.lower())
        self._api_prefix = "/api/"

    def _build_url(self, path, query=None):
        clean = normalize_api_path(path)
        url = self.profile.server.rstrip("/") + clean
        if query:
            if not isinstance(query, dict):
                raise CliError("--query must decode to a JSON object", code="invalid_query")
            try:
                encoded = urllib.parse.urlencode(query, doseq=True)
                encoded_bytes = encoded.encode("ascii")
            except (TypeError, ValueError, UnicodeError) as exc:
                raise CliError(
                    "Query cannot be encoded safely",
                    code="invalid_query",
                    details={"reason": str(exc)},
                )
            if len(encoded_bytes) > MAX_ENCODED_QUERY_BYTES:
                raise CliError(
                    "Encoded query exceeds the safe URL size limit",
                    code="invalid_query",
                    details={
                        "encoded_bytes": len(encoded_bytes),
                        "max_encoded_bytes": MAX_ENCODED_QUERY_BYTES,
                        "next": "Use narrower filters or a documented request-body endpoint",
                    },
                )
            if encoded:
                url += "?" + encoded
        return url, clean

    def _validate_next_url(self, value):
        absolute = urllib.parse.urljoin(self.profile.server.rstrip("/") + "/", value)
        parts = urllib.parse.urlsplit(absolute)
        origin = (parts.scheme.lower(), parts.netloc.lower())
        if origin != self._origin or not parts.path.startswith(self._api_prefix):
            raise CliError(
                "Refusing to send credentials to a pagination URL outside the configured API",
                code="unsafe_pagination_url",
                details={"next_origin": "%s://%s" % origin},
            )
        normalize_api_path(parts.path)
        return absolute, parts.path

    def _send(
        self,
        method,
        url,
        path,
        body=None,
        content_type=None,
        extra_headers=None,
        response_handler=None,
    ):
        method = method.upper()
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Authorization": "Bearer " + self.profile.access_token,
            "User-Agent": "surveymonkey-apply-skill/1.0",
        }
        if content_type:
            headers["Content-Type"] = content_type
        if extra_headers:
            headers.update(extra_headers)
        _validate_header_values(headers)
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        allowed_attempts = self.retries + 1 if method in SAFE_METHODS else 1

        for attempt in range(allowed_attempts):
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    response_headers = _headers_dict(response.headers)
                    try:
                        if response_handler is not None:
                            return response_handler(
                                response,
                                int(response.status),
                                response_headers,
                            )
                        response_body = _read_bounded_response(response)
                    except _ResponseTooLarge as exc:
                        details = {
                            "method": method,
                            "path": path,
                            "status": int(response.status),
                            "bytes_read": exc.bytes_read,
                            "max_buffered_bytes": MAX_BUFFERED_RESPONSE_BYTES,
                        }
                        if method in SAFE_METHODS:
                            details["next"] = "Repeat this GET with --output to stream it to disk"
                        else:
                            details.update(
                                {
                                    "request_succeeded": True,
                                    "next": "Do not replay the mutation; verify live state",
                                }
                            )
                        raise ApiError(
                            "SurveyMonkey Apply response exceeded the in-memory limit",
                            status=int(response.status),
                            details=details,
                        )
                    except (http.client.HTTPException, OSError, EOFError) as exc:
                        retryable = method in SAFE_METHODS
                        if retryable and attempt + 1 < allowed_attempts:
                            self.sleeper(min(8.0, float(2 ** attempt)))
                            continue
                        details = {
                            "method": method,
                            "path": path,
                            "status": int(response.status),
                            "reason": str(exc),
                            "response_body_incomplete": True,
                        }
                        if method not in SAFE_METHODS:
                            details["outcome_unknown"] = True
                            details["next"] = (
                                "The server returned headers but the body was interrupted; "
                                "inspect the target before deciding whether to retry"
                            )
                        raise ApiError(
                            "SurveyMonkey Apply response ended before its body was complete",
                            status=int(response.status),
                            details=details,
                            retryable=retryable,
                        )
                    return ApiResponse(
                        status=int(response.status),
                        method=method,
                        path=path,
                        headers=response_headers,
                        body=response_body,
                    )
            except urllib.error.HTTPError as exc:
                response_headers = _headers_dict(exc.headers or {})
                body_incomplete = False
                try:
                    response_body = exc.read(MAX_ERROR_BODY + 1)
                except (http.client.HTTPException, OSError, EOFError):
                    response_body = b""
                    body_incomplete = True
                status = int(exc.code)
                retryable = method in SAFE_METHODS and status in RETRYABLE_STATUSES
                if retryable and attempt + 1 < allowed_attempts:
                    self.sleeper(_retry_delay(response_headers, attempt))
                    continue
                details = {"method": method, "path": path}
                if body_incomplete:
                    details["response_body_incomplete"] = True
                error_text = _safe_error_text(response_body)
                if error_text:
                    details["response"] = error_text
                if status == 403:
                    details["hint"] = (
                        "403 can mean an expired token or insufficient Apply permissions; "
                        "do not refresh blindly"
                    )
                if method not in SAFE_METHODS and status >= 500:
                    details["outcome_unknown"] = True
                    details["next"] = "Inspect the target before deciding whether to retry"
                raise ApiError(
                    "SurveyMonkey Apply API returned HTTP %s" % status,
                    status=status,
                    details=details,
                    retryable=retryable,
                )
            except (
                urllib.error.URLError,
                TimeoutError,
                socket.timeout,
                http.client.HTTPException,
                ConnectionError,
                OSError,
            ) as exc:
                retryable = method in SAFE_METHODS
                if retryable and attempt + 1 < allowed_attempts:
                    self.sleeper(min(8.0, float(2 ** attempt)))
                    continue
                details = {
                    "method": method,
                    "path": path,
                    "reason": str(getattr(exc, "reason", exc)),
                }
                if method not in SAFE_METHODS:
                    details["outcome_unknown"] = True
                    details["next"] = "Inspect the target before deciding whether to retry"
                raise ApiError(
                    "SurveyMonkey Apply request failed before a response was received",
                    details=details,
                    retryable=retryable,
                )

        raise AssertionError("request loop exhausted")

    def request(
        self,
        method,
        path,
        *,
        query=None,
        json_body=_MISSING_JSON_BODY,
        body_bytes=None,
        content_type=None,
        extra_headers=None,
    ):
        if json_body is not _MISSING_JSON_BODY and body_bytes is not None:
            raise CliError("Choose either a JSON body or a file body", code="invalid_body")
        payload = body_bytes
        selected_content_type = content_type
        if json_body is not _MISSING_JSON_BODY:
            try:
                payload = json.dumps(
                    json_body,
                    ensure_ascii=False,
                    allow_nan=False,
                ).encode("utf-8")
            except (TypeError, ValueError, RecursionError) as exc:
                raise CliError(
                    "JSON request body is not serializable as standard JSON",
                    code="invalid_json",
                    details={"reason": str(exc)},
                )
            selected_content_type = selected_content_type or "application/json"
        elif body_bytes is not None:
            selected_content_type = selected_content_type or "application/octet-stream"
        url, clean = self._build_url(path, query)
        return self._send(
            method, url, clean, payload, selected_content_type, extra_headers
        )

    def download(
        self,
        path,
        output,
        *,
        query=None,
        force=False,
        extra_headers=None,
        max_bytes=1024 * 1024 * 1024,
    ):
        if max_bytes < 1 or max_bytes > MAX_DOWNLOAD_BYTES:
            raise CliError(
                "Download limit must be between 1 byte and 20 GiB",
                code="invalid_output",
            )
        url, clean = self._build_url(path, query)
        target = _prepare_output_path(output, force)

        def handler(response, status, headers):
            return _stream_response_file(
                response,
                status,
                "GET",
                clean,
                headers,
                target,
                force,
                max_bytes,
            )

        return self._send(
            "GET",
            url,
            clean,
            extra_headers=extra_headers,
            response_handler=handler,
        )

    def request_next(self, value, extra_headers=None):
        url, path = self._validate_next_url(value)
        return self._send("GET", url, path, extra_headers=extra_headers)


def paginate(client, path, query=None, max_pages=100, extra_headers=None):
    if max_pages < 1 or max_pages > MAX_PAGES:
        raise CliError("--max-pages must be between 1 and 1000", code="invalid_pagination")
    pages = 0
    results = []
    page_metadata = []
    next_url = None
    last = None
    response_bytes = 0
    while pages < max_pages:
        response = (
            client.request("GET", path, query=query, extra_headers=extra_headers)
            if pages == 0
            else client.request_next(next_url, extra_headers=extra_headers)
        )
        pages += 1
        response_bytes += len(response.body)
        if response_bytes > MAX_PAGINATED_RESPONSE_BYTES:
            raise CliError(
                "Paginated response exceeded the aggregate in-memory limit",
                code="pagination_limit",
                details={
                    "pages": pages,
                    "response_bytes": response_bytes,
                    "max_response_bytes": MAX_PAGINATED_RESPONSE_BYTES,
                    "next": "Use narrower filters or retrieve pages individually",
                },
            )
        data = response.json()
        if isinstance(data, list):
            if len(results) + len(data) > MAX_PAGINATED_RESULTS:
                raise CliError(
                    "Paginated response exceeded the result-count limit",
                    code="pagination_limit",
                    details={"max_results": MAX_PAGINATED_RESULTS},
                )
            results.extend(data)
            last = {"next": None, "previous": None, "per_page": len(data)}
            break
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise CliError(
                "--all-pages expected a paginated response with a results array",
                code="invalid_pagination_response",
                details={"status": response.status, "page": pages},
            )
        if len(results) + len(data["results"]) > MAX_PAGINATED_RESULTS:
            raise CliError(
                "Paginated response exceeded the result-count limit",
                code="pagination_limit",
                details={
                    "pages": pages,
                    "max_results": MAX_PAGINATED_RESULTS,
                    "next": "Use narrower filters or retrieve pages individually",
                },
            )
        results.extend(data["results"])
        # Apply's live list envelope contains useful fields that the published
        # OpenAPI snapshot does not model, including count, filters_applied,
        # page, num_pages, and sort. Keep every envelope field except the
        # already aggregated results so callers do not lose additive metadata.
        page_metadata.append(
            {key: value for key, value in data.items() if key != "results"}
        )
        last = data
        next_url = data.get("next")
        if not next_url:
            break
    if next_url:
        raise CliError(
            "Pagination stopped at --max-pages before reaching the end",
            code="pagination_limit",
            details={"pages": pages, "result_count": len(results)},
        )
    return {
        "results": results,
        "page_metadata": page_metadata,
        "pagination": {
            "pages": pages,
            "result_count": len(results),
            "response_bytes": response_bytes,
            "per_page": (last or {}).get("per_page"),
            "previous": (last or {}).get("previous"),
            "next": None,
        },
    }


def response_payload(response, mutation=False):
    base = {
        "ok": True,
        "status": response.status,
        "method": response.method,
        "path": response.path,
        "content_type": response.content_type or None,
    }
    if not response.body:
        return {**base, "data": None}
    if response.content_type == "application/json" or response.body.lstrip()[:1] in (b"{", b"["):
        try:
            return {**base, "data": response.json()}
        except CliError:
            if not mutation:
                raise
            return {
                **base,
                "request_succeeded": True,
                "response_warning": "2xx mutation response was not valid JSON",
                "response_bytes": len(response.body),
                "response_sha256": hashlib.sha256(response.body).hexdigest(),
                "next": "Do not replay the mutation; verify live state",
            }
    try:
        text = response.body.decode("utf-8")
    except UnicodeDecodeError:
        if mutation:
            return {
                **base,
                "request_succeeded": True,
                "response_warning": "2xx mutation response body was binary",
                "response_bytes": len(response.body),
                "response_sha256": hashlib.sha256(response.body).hexdigest(),
                "next": "Do not replay the mutation; verify live state",
            }
        raise CliError(
            "Binary response requires --output",
            code="binary_output_required",
            details={"status": response.status, "content_type": response.content_type or None},
        )
    if len(response.body) > 65536:
        if mutation:
            return {
                **base,
                "request_succeeded": True,
                "response_warning": "2xx mutation response was too large to print",
                "response_bytes": len(response.body),
                "response_sha256": hashlib.sha256(response.body).hexdigest(),
                "next": "Do not replay the mutation; verify live state",
            }
        raise CliError(
            "Large non-JSON response requires --output",
            code="output_required",
            details={"bytes": len(response.body)},
        )
    return {**base, "text": text}


def _prepare_output_path(output, force):
    try:
        lexical = Path(output).expanduser()
        if not lexical.is_absolute():
            lexical = Path.cwd() / lexical
        lexical = Path(os.path.abspath(str(lexical)))
        if lexical.is_symlink():
            raise CliError(
                "Output path cannot be a symbolic link",
                code="unsafe_output",
                details={"path": str(lexical)},
            )
        path = lexical.parent.resolve() / lexical.name
        if path.is_symlink():
            raise CliError(
                "Output path cannot be a symbolic link",
                code="unsafe_output",
                details={"path": str(path)},
            )
        if path.exists() and not force:
            raise CliError(
                "Output file already exists",
                code="output_exists",
                details={
                    "path": str(path),
                    "next": "Choose another path or pass --force-output",
                },
            )
        path.parent.mkdir(parents=True, exist_ok=True)
    except CliError:
        raise
    except OSError as exc:
        raise CliError(
            "Could not prepare download output path",
            code="file_error",
            details={"path": str(output), "reason": str(exc)},
        )
    return path


def _commit_private_temp(temp_name, path, force):
    try:
        if force:
            os.replace(temp_name, path)
        else:
            os.link(temp_name, path)
            os.unlink(temp_name)
        os.chmod(path, 0o600)
    except FileExistsError:
        raise CliError(
            "Output file appeared while writing",
            code="output_exists",
            details={"path": str(path)},
        )
    except OSError:
        raise CliError(
            "Could not commit download output",
            code="file_error",
            details={"path": str(path)},
        )


def _stream_response_file(
    response,
    status,
    method,
    request_path,
    headers,
    path,
    force,
    max_bytes,
):
    fd = None
    temp_name = None
    try:
        fd, temp_name = tempfile.mkstemp(
            prefix=".smapply-download-", dir=str(path.parent)
        )
    except OSError as exc:
        raise CliError(
            "Could not create private download file",
            code="file_error",
            details={"path": str(path), "reason": str(exc)},
        )
    digest = hashlib.sha256()
    total = 0
    try:
        try:
            os.fchmod(fd, 0o600)
            handle = os.fdopen(fd, "wb")
            fd = None
        except OSError as exc:
            raise CliError(
                "Could not secure private download file",
                code="file_error",
                details={"path": str(path), "reason": str(exc)},
            )
        with handle:
            while True:
                chunk = response.read(READ_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise CliError(
                        "Download exceeded --max-download-bytes",
                        code="download_too_large",
                        details={
                            "bytes_read": total,
                            "max_bytes": max_bytes,
                            "output": str(path),
                        },
                    )
                try:
                    handle.write(chunk)
                except OSError as exc:
                    raise CliError(
                        "Could not write download output",
                        code="file_error",
                        details={"path": str(path), "reason": str(exc)},
                    )
                digest.update(chunk)
            try:
                handle.flush()
                os.fsync(handle.fileno())
            except OSError as exc:
                raise CliError(
                    "Could not durably write download output",
                    code="file_error",
                    details={"path": str(path), "reason": str(exc)},
                )
        _commit_private_temp(temp_name, path, force)
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if temp_name and os.path.exists(temp_name):
            try:
                os.unlink(temp_name)
            except OSError:
                pass
    return {
        "ok": True,
        "status": status,
        "method": method,
        "path": request_path,
        "output": str(path),
        "bytes": total,
        "sha256": digest.hexdigest(),
        "content_type": headers.get("content-type", "").split(";", 1)[0].strip().lower() or None,
    }


def write_response_file(response, output, force=False):
    path = _prepare_output_path(output, force)
    return _stream_response_file(
        _BytesResponse(response.body),
        response.status,
        response.method,
        response.path,
        response.headers,
        path,
        force,
        max(1, len(response.body)),
    )


class _BytesResponse:
    def __init__(self, value):
        self._value = value
        self._offset = 0

    def read(self, size=-1):
        if self._offset >= len(self._value):
            return b""
        if size is None or size < 0:
            size = len(self._value) - self._offset
        result = self._value[self._offset : self._offset + size]
        self._offset += len(result)
        return result
