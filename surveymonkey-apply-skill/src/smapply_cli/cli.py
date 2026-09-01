"""Argument parsing and JSON-only command dispatch."""

import argparse
import hashlib
import json
import math
import re
import sys
import urllib.parse
from pathlib import Path

from .auth import refresh_profile, revoke_profile_token
from .config import (
    configure_profile,
    list_profiles,
    load_profile,
    profile_mutation_lock,
    remove_profile,
)
from .errors import CliError
from .payloads import encode_multipart_file, read_body_file
from .spec import (
    describe_operation,
    get_schema,
    list_operations,
    list_schemas,
    list_tags,
    match_operation,
    normalize_api_path,
    spec_info,
)
from .transport import (
    ApiClient,
    MAX_DOWNLOAD_BYTES,
    MAX_ENCODED_QUERY_BYTES,
    paginate,
    response_payload,
)
from .validation import validate_request_body


MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
HEADER_NAME_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
ALLOWED_EXTRA_HEADERS = {
    "apply-automations",
    "apply-notify",
    "apply-notify-message",
}
MAX_JSON_DEPTH = 100
MAX_JSON_INTEGER_DIGITS = 1000
MAX_QUERY_FILE_BYTES = 64 * 1024


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise CliError(
            "Invalid command arguments",
            code="invalid_arguments",
            details={"reason": message},
        )


def print_json(value):
    # ASCII escaping keeps stdout valid even when an upstream response contains
    # an unpaired Unicode surrogate that Python's JSON decoder preserves.
    print(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False))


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


def parse_json(value, label):
    try:
        result = json.loads(
            value,
            parse_constant=_reject_nonstandard_json_constant,
            parse_float=_parse_finite_json_float,
            parse_int=_parse_bounded_json_int,
        )
        _validate_json_depth(result)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        details = {"reason": str(exc)}
        if isinstance(exc, json.JSONDecodeError):
            details.update({"line": exc.lineno, "column": exc.colno, "reason": exc.msg})
        raise CliError(
            "%s must be valid JSON" % label,
            code="invalid_json",
            details=details,
        )
    return result


def parse_json_file(path, label, max_bytes=None):
    try:
        raw = read_body_file(path, max_bytes=max_bytes)
    except CliError as exc:
        if exc.payload["error"]["code"] == "file_error":
            exc.payload["error"]["message"] = "Could not read %s" % label
        raise
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CliError(
            "%s must be UTF-8 JSON" % label,
            code="invalid_json",
            details={"path": str(path), "reason": str(exc)},
        )
    return parse_json(text, label), raw


def _json_bytes(value):
    try:
        _validate_json_depth(value)
        return json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise CliError(
            "Request body is not safely serializable as standard JSON",
            code="invalid_json",
            details={"reason": str(exc)},
        )


def _media_type(value):
    return value.split(";", 1)[0].strip().lower() if value else None


def _effective_content_type(body_kind, requested):
    if requested:
        return requested
    if body_kind in ("json", "json-file"):
        return "application/json"
    if body_kind == "file":
        return "application/octet-stream"
    return None


def _validate_query_values(query):
    for key, value in query.items():
        values = value if isinstance(value, list) else [value]
        if not isinstance(key, str) or not key:
            raise CliError("Query keys must be non-empty strings", code="invalid_query")
        if isinstance(value, dict) or any(
            isinstance(item, (dict, list)) or item is None for item in values
        ):
            raise CliError(
                "Query values must be scalars or arrays of scalars",
                code="invalid_query",
                details={"key": key},
            )


def _encode_query(query):
    try:
        return urllib.parse.urlencode(query, doseq=True).encode("ascii")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise CliError(
            "Query cannot be encoded safely",
            code="invalid_query",
            details={"reason": str(exc)},
        )


def validate_header_value(name, header_value):
    has_control = any(
        (ord(char) < 32 and char != "\t") or ord(char) == 127
        for char in header_value
    )
    try:
        header_value.encode("latin-1")
        encodable = True
    except UnicodeEncodeError:
        encodable = False
    if (
        not HEADER_NAME_RE.fullmatch(name)
        or has_control
        or not encodable
        or len(name) > 128
        or len(header_value) > 8192
    ):
        raise CliError("Invalid HTTP header", code="invalid_header")


def parse_headers(values):
    headers = {}
    for value in values:
        if ":" not in value:
            raise CliError(
                "--header must use 'Name: value' syntax",
                code="invalid_header",
            )
        name, header_value = value.split(":", 1)
        name = name.strip()
        header_value = header_value.strip()
        lower = name.lower()
        validate_header_value(name, header_value)
        if lower not in ALLOWED_EXTRA_HEADERS:
            raise CliError(
                "Header is not in the skill's reviewed Apply header allowlist",
                code="forbidden_header",
                details={
                    "header": name,
                    "allowed": sorted(ALLOWED_EXTRA_HEADERS),
                    "next": "Use --content-type for Content-Type; authorization and transport headers are profile-managed",
                },
            )
        if lower in headers:
            raise CliError(
                "Duplicate HTTP headers are not allowed",
                code="invalid_header",
                details={"header": lower},
            )
        if lower == "apply-automations" and header_value != "full":
            raise CliError(
                "apply-automations accepts only the documented value 'full'",
                code="invalid_header",
            )
        if lower == "apply-notify":
            header_value = header_value.lower()
            if header_value not in ("true", "false"):
                raise CliError(
                    "apply-notify must be true or false",
                    code="invalid_header",
                )
        headers[lower] = header_value
    if "apply-notify-message" in headers and headers.get("apply-notify") != "true":
        raise CliError(
            "apply-notify-message requires apply-notify: true",
            code="invalid_header",
        )
    return headers


def add_profile_argument(parser):
    parser.add_argument("--profile", default="default", help="Stored profile name")


def build_parser():
    parser = JsonArgumentParser(
        prog="smapply",
        description="SurveyMonkey Apply API CLI (JSON output; embedded OpenAPI discovery)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("profiles", help="List configured profiles without secrets")

    configure = subparsers.add_parser(
        "configure", help="Interactively store a tenant and OAuth credentials"
    )
    configure.add_argument("--server", required=True, help="Tenant origin, e.g. https://example.smapply.io")
    add_profile_argument(configure)
    configure.add_argument(
        "--replace",
        action="store_true",
        help="Explicitly replace an existing stored profile and its rotating credentials",
    )

    remove = subparsers.add_parser("remove-profile", help="Delete one local credential profile")
    add_profile_argument(remove)
    remove.add_argument("--confirm", action="store_true", help="Confirm credential deletion")

    refresh = subparsers.add_parser("refresh", help="Rotate the access and refresh tokens once")
    add_profile_argument(refresh)
    refresh.add_argument("--timeout", type=float, default=30.0)

    revoke = subparsers.add_parser(
        "revoke-token", help="Revoke the stored access or refresh token remotely"
    )
    add_profile_argument(revoke)
    revoke.add_argument("--token", choices=["access", "refresh"], required=True)
    revoke.add_argument("--timeout", type=float, default=30.0)
    revoke.add_argument("--confirm", action="store_true", help="Confirm remote revocation")

    subparsers.add_parser("spec-info", help="Show snapshot provenance and known limitations")
    subparsers.add_parser("tags", help="List API documentation domains")

    operations = subparsers.add_parser("operations", help="Search embedded API operations")
    operations.add_argument("--tag")
    operations.add_argument("--method", choices=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
    operations.add_argument("--search")

    describe = subparsers.add_parser("describe", help="Describe one API operation")
    describe.add_argument("method", choices=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
    describe.add_argument("path")

    schemas = subparsers.add_parser("schemas", help="List component schemas")
    schemas.add_argument("--search")

    schema = subparsers.add_parser("schema", help="Print one component schema")
    schema.add_argument("name")
    schema.add_argument(
        "--resolve-depth",
        type=int,
        default=0,
        help="Resolve component references to this depth (default: leave $ref values)",
    )

    request = subparsers.add_parser("request", help="Make an authenticated Apply API request")
    request.add_argument("method", choices=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
    request.add_argument("path", help="Tenant-relative path beginning /api/")
    add_profile_argument(request)
    query_group = request.add_mutually_exclusive_group()
    query_group.add_argument("--query", help="JSON object of query parameters")
    query_group.add_argument(
        "--query-json-file",
        help="Read query parameters from a JSON object file",
    )
    body_group = request.add_mutually_exclusive_group()
    body_group.add_argument("--body", help="JSON request body")
    body_group.add_argument("--body-json-file", help="Read a JSON request body from a file")
    body_group.add_argument("--body-file", help="Read an opaque request body (for file upload)")
    body_group.add_argument(
        "--multipart-file",
        metavar="FIELD=PATH",
        help="Encode one named multipart file field (for application uploads)",
    )
    request.add_argument("--content-type", help="Override request Content-Type")
    request.add_argument(
        "--header",
        action="append",
        default=[],
        help="Additional non-authentication header, as 'Name: value' (repeatable)",
    )
    request.add_argument("--output", help="Write the response body to this file")
    request.add_argument("--force-output", action="store_true", help="Replace an existing output file")
    request.add_argument(
        "--max-download-bytes",
        type=int,
        default=1024 * 1024 * 1024,
        help="Stop a streamed download above this size (default: 1 GiB; maximum: 20 GiB)",
    )
    request.add_argument("--all-pages", action="store_true", help="Follow same-origin list pagination")
    request.add_argument("--max-pages", type=int, default=100)
    request.add_argument("--timeout", type=float, default=30.0)
    request.add_argument("--retries", type=int, default=2, help="Retries for safe methods only")
    request.add_argument(
        "--confirm-mutation",
        action="store_true",
        help="Confirm an authorized POST, PUT, PATCH, or DELETE",
    )
    request.add_argument(
        "--allow-unknown-operation",
        action="store_true",
        help="Allow an operation absent from the embedded snapshot after manual review",
    )
    request.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and show the request plan without loading credentials or sending it",
    )
    request.add_argument(
        "--show-body",
        action="store_true",
        help="Include a JSON body in dry-run output (may expose sensitive data)",
    )
    request.add_argument(
        "--show-query",
        action="store_true",
        help="Include file-backed query values in dry-run output (may expose sensitive data)",
    )
    request.add_argument(
        "--allow-schema-mismatch",
        action="store_true",
        help="Proceed despite advisory OpenAPI body-validation errors after review",
    )
    return parser


def _body_summary(json_body, body_bytes, json_body_present):
    if json_body_present:
        encoded = _json_bytes(json_body)
        summary = {
            "kind": "json",
            "json_type": type(json_body).__name__,
            "transmitted_bytes": len(encoded),
            "transmitted_sha256": hashlib.sha256(encoded).hexdigest(),
        }
        if isinstance(json_body, dict):
            summary["top_level_keys"] = sorted(str(key) for key in json_body)
        return summary
    if body_bytes is not None:
        return {
            "kind": "bytes",
            "transmitted_bytes": len(body_bytes),
            "transmitted_sha256": hashlib.sha256(body_bytes).hexdigest(),
        }
    return None


def _request_plan(
    args,
    query,
    query_source,
    body_kind,
    headers,
    json_body,
    body_bytes,
    query_source_bytes=None,
    body_source_bytes=None,
    body_source_summary=None,
):
    match = match_operation(args.method, args.path)
    if not match and not args.allow_unknown_operation:
        raise CliError(
            "Operation is absent from the embedded OpenAPI snapshot",
            code="unknown_operation",
            details={
                "method": args.method,
                "path": normalize_api_path(args.path),
                "next": "Run operations/describe, or pass --allow-unknown-operation after reviewing current docs",
            },
        )
    encoded_query = _encode_query(query)
    if len(encoded_query) > MAX_ENCODED_QUERY_BYTES:
        raise CliError(
            "Encoded query exceeds the safe URL size limit",
            code="invalid_query",
            details={
                "encoded_bytes": len(encoded_query),
                "max_encoded_bytes": MAX_ENCODED_QUERY_BYTES,
                "next": "Use narrower filters or a documented request-body endpoint",
            },
        )
    effective_content_type = _effective_content_type(body_kind, args.content_type)
    body_summary = _body_summary(
        json_body,
        body_bytes,
        body_kind in ("json", "json-file"),
    )
    if body_summary is not None and body_source_bytes is not None:
        body_summary["source_file_bytes"] = len(body_source_bytes)
        body_summary["source_file_sha256"] = hashlib.sha256(body_source_bytes).hexdigest()
    if body_summary is not None and body_source_summary is not None:
        body_summary.update(body_source_summary)
    query_summary = {
        "keys": sorted(str(key) for key in query),
        "encoded_bytes": len(encoded_query),
        "encoded_query_sha256": hashlib.sha256(encoded_query).hexdigest(),
    }
    if query_source_bytes is not None:
        query_summary["source_file_bytes"] = len(query_source_bytes)
        query_summary["source_file_sha256"] = hashlib.sha256(query_source_bytes).hexdigest()
    result = {
        "ok": True,
        "dry_run": True,
        "method": args.method,
        "path": normalize_api_path(args.path),
        "matched_template": match[0] if match else None,
        "query": query if query_source != "file" or args.show_query else None,
        "query_source": query_source,
        "query_summary": query_summary,
        "headers": headers,
        "body_kind": body_kind,
        "body_summary": body_summary,
        "content_type": effective_content_type,
        "mutating": args.method in MUTATING_METHODS,
        "all_pages": args.all_pages,
        "output": str(Path(args.output).expanduser()) if args.output else None,
        "force_output": bool(args.force_output) if args.output else None,
        "max_download_bytes": args.max_download_bytes if args.output else None,
        "profile": args.profile,
        "limits": {
            "timeout_seconds": args.timeout,
            "safe_retries": args.retries,
            "max_pages": args.max_pages if args.all_pages else None,
        },
    }
    if args.show_body and body_kind in ("json", "json-file"):
        result["body"] = json_body
    return result


def command_request(args):
    query_source_bytes = None
    if args.query_json_file:
        query, query_source_bytes = parse_json_file(
            args.query_json_file,
            "--query-json-file",
            max_bytes=MAX_QUERY_FILE_BYTES,
        )
        query_source = "file"
    else:
        query = parse_json(args.query or "{}", "--query")
        query_source = "inline" if args.query else "default"
    if not isinstance(query, dict):
        raise CliError("--query must be a JSON object", code="invalid_query")
    _validate_query_values(query)
    json_body = None
    body_bytes = None
    body_source_bytes = None
    body_source_summary = None
    body_kind = None
    if args.body is not None:
        json_body = parse_json(args.body, "--body")
        body_kind = "json"
    elif args.body_json_file:
        json_body, body_source_bytes = parse_json_file(
            args.body_json_file, "--body-json-file"
        )
        body_kind = "json-file"
    elif args.body_file:
        body_bytes = read_body_file(args.body_file)
        body_source_bytes = body_bytes
        body_kind = "file"
    elif args.multipart_file:
        if args.content_type:
            raise CliError(
                "--multipart-file sets Content-Type automatically",
                code="invalid_multipart",
            )
        body_bytes, args.content_type, body_source_summary = encode_multipart_file(
            args.multipart_file
        )
        body_kind = "multipart-file"

    headers = parse_headers(args.header)
    if args.content_type:
        validate_header_value("Content-Type", args.content_type)
    effective_content_type = _effective_content_type(body_kind, args.content_type)
    validation_json_body = json_body
    validation_json_body_present = body_kind in ("json", "json-file")
    if body_kind == "file" and _media_type(effective_content_type) == "application/json":
        try:
            body_text = body_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CliError(
                "--body-file with application/json must contain UTF-8 JSON",
                code="invalid_json",
                details={"reason": str(exc)},
            )
        validation_json_body = parse_json(body_text, "--body-file")
        validation_json_body_present = True
    if args.show_body and not args.dry_run:
        raise CliError("--show-body is valid only with --dry-run", code="invalid_option")
    if args.show_body and body_kind not in ("json", "json-file"):
        raise CliError("--show-body requires a JSON body", code="invalid_option")
    if args.show_query and not args.dry_run:
        raise CliError("--show-query is valid only with --dry-run", code="invalid_option")
    plan = _request_plan(
        args,
        query,
        query_source,
        body_kind,
        headers,
        json_body,
        body_bytes,
        query_source_bytes,
        body_source_bytes,
        body_source_summary,
    )
    if plan["path"] in ("/api/o/token/", "/api/o/revoke_token/"):
        raise CliError(
            "Token endpoints are available only through refresh and revoke-token",
            code="managed_auth_endpoint",
            details={"path": plan["path"]},
        )
    validation = validate_request_body(
        args.method,
        args.path,
        validation_json_body,
        body_kind is not None,
        validation_json_body_present,
        effective_content_type,
    )
    plan["validation"] = validation
    if validation and validation["errors"] and not args.allow_schema_mismatch:
        failure_details = {
            **validation,
            "request": {
                "method": plan["method"],
                "path": plan["path"],
                "content_type": plan["content_type"],
                "body_summary": plan["body_summary"],
            },
            "next": (
                "Correct the payload or pass --allow-schema-mismatch only after "
                "verifying current official docs and tenant behavior"
            ),
        }
        if args.show_body and body_kind in ("json", "json-file"):
            failure_details["request"]["body"] = json_body
        raise CliError(
            "Request body conflicts with the embedded advisory schema",
            code="schema_validation_failed",
            details=failure_details,
        )
    if args.all_pages and args.method != "GET":
        raise CliError("--all-pages is valid only for GET", code="invalid_pagination")
    if args.all_pages and args.output:
        raise CliError("--all-pages cannot be combined with --output", code="invalid_pagination")
    if args.max_pages < 1 or args.max_pages > 1000:
        raise CliError("--max-pages must be between 1 and 1000", code="invalid_pagination")
    if args.output and args.method != "GET":
        raise CliError(
            "--output is allowed only for GET requests",
            code="invalid_output",
            details={"next": "Use a dedicated GET endpoint for downloads"},
        )
    if args.output and body_kind is not None:
        raise CliError("--output GET requests cannot include a body", code="invalid_output")
    if args.force_output and not args.output:
        raise CliError("--force-output requires --output", code="invalid_output")
    if args.max_download_bytes < 1 or args.max_download_bytes > MAX_DOWNLOAD_BYTES:
        raise CliError(
            "--max-download-bytes must be between 1 byte and 20 GiB",
            code="invalid_output",
        )
    if (
        not math.isfinite(args.timeout)
        or args.timeout <= 0
        or args.timeout > 300
        or args.retries < 0
        or args.retries > 5
    ):
        raise CliError(
            "--timeout must be in (0, 300] seconds and --retries between 0 and 5",
            code="invalid_option",
        )
    if args.dry_run:
        return plan
    if args.method in MUTATING_METHODS and not args.confirm_mutation:
        raise CliError(
            "Mutating requests require --confirm-mutation after authorization and preflight inspection",
            code="mutation_not_confirmed",
            details={"method": args.method, "path": plan["path"]},
        )
    profile = load_profile(args.profile)
    client = ApiClient(
        profile,
        timeout=args.timeout,
        retries=args.retries,
    )
    if args.output:
        return client.download(
            args.path,
            args.output,
            query=query,
            force=args.force_output,
            extra_headers=headers,
            max_bytes=args.max_download_bytes,
        )
    if args.all_pages:
        data = paginate(
            client,
            args.path,
            query=query,
            max_pages=args.max_pages,
            extra_headers=headers,
        )
        return {
            "ok": True,
            "status": 200,
            "method": "GET",
            "path": normalize_api_path(args.path),
            "data": data["results"],
            "page_metadata": data["page_metadata"],
            "pagination": data["pagination"],
        }
    request_kwargs = {
        "query": query,
        "content_type": effective_content_type,
        "extra_headers": headers,
    }
    if body_kind in ("json", "json-file"):
        request_kwargs["json_body"] = json_body
    elif body_bytes is not None:
        request_kwargs["body_bytes"] = body_bytes
    response = client.request(args.method, args.path, **request_kwargs)
    return response_payload(response, mutation=args.method in MUTATING_METHODS)


def dispatch(args):
    if args.command == "profiles":
        return {"ok": True, "profiles": list_profiles()}
    if args.command == "configure":
        with profile_mutation_lock(args.profile):
            return {
                "ok": True,
                "profile": configure_profile(
                    args.profile,
                    args.server,
                    replace_existing=args.replace,
                ),
            }
    if args.command == "remove-profile":
        if not args.confirm:
            raise CliError(
                "remove-profile requires --confirm",
                code="deletion_not_confirmed",
                details={"profile": args.profile},
            )
        with profile_mutation_lock(args.profile):
            return {"ok": True, **remove_profile(args.profile)}
    if args.command == "refresh":
        with profile_mutation_lock(args.profile):
            profile = load_profile(args.profile)
            return {"ok": True, **refresh_profile(profile, timeout=args.timeout)}
    if args.command == "revoke-token":
        if not args.confirm:
            raise CliError(
                "revoke-token requires --confirm",
                code="revocation_not_confirmed",
                details={"profile": args.profile, "token_kind": args.token},
            )
        with profile_mutation_lock(args.profile):
            profile = load_profile(args.profile)
            return {
                "ok": True,
                **revoke_profile_token(profile, args.token, timeout=args.timeout),
            }
    if args.command == "spec-info":
        return {"ok": True, "spec": spec_info()}
    if args.command == "tags":
        return {"ok": True, "tags": list_tags()}
    if args.command == "operations":
        operations = list_operations(args.tag, args.method, args.search)
        return {"ok": True, "count": len(operations), "operations": operations}
    if args.command == "describe":
        return {"ok": True, "operation": describe_operation(args.method, args.path)}
    if args.command == "schemas":
        schemas = list_schemas(args.search)
        return {"ok": True, "count": len(schemas), "schemas": schemas}
    if args.command == "schema":
        if args.resolve_depth < 0 or args.resolve_depth > 10:
            raise CliError("--resolve-depth must be between 0 and 10", code="invalid_depth")
        return {"ok": True, **get_schema(args.name, args.resolve_depth)}
    if args.command == "request":
        return command_request(args)
    raise CliError("Unknown command", code="unknown_command")


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        print_json(dispatch(args))
        return 0
    except CliError as exc:
        print_json(exc.payload)
        return exc.exit_code
    except KeyboardInterrupt:
        error = CliError("Interrupted", code="interrupted", exit_code=130)
        print_json(error.payload)
        return error.exit_code


if __name__ == "__main__":
    sys.exit(main())
