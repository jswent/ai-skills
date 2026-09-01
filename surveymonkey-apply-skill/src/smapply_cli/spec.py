"""Offline discovery over the embedded Apply OpenAPI snapshot."""

import copy
import re
from urllib.parse import urlsplit

from ._openapi import OPENAPI, OPENAPI_META
from .errors import CliError


HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")


def iter_operations():
    for path, path_item in OPENAPI.get("paths", {}).items():
        for method in HTTP_METHODS:
            operation = path_item.get(method)
            if operation:
                yield method.upper(), path, path_item, operation


def operation_record(method, path, operation):
    return {
        "method": method,
        "path": path,
        "tags": operation.get("tags", []),
        "summary": operation.get("summary", ""),
        "mutating": method not in ("GET", "HEAD", "OPTIONS"),
    }


def list_operations(tag=None, method=None, search=None):
    wanted_method = method.upper() if method else None
    needle = search.lower() if search else None
    records = []
    for current_method, path, _path_item, operation in iter_operations():
        if wanted_method and current_method != wanted_method:
            continue
        if tag and tag.lower() not in [item.lower() for item in operation.get("tags", [])]:
            continue
        record = operation_record(current_method, path, operation)
        if needle:
            haystack = " ".join(
                [path, record["summary"], " ".join(record["tags"])]
            ).lower()
            if needle not in haystack:
                continue
        records.append(record)
    return records


def list_tags():
    counts = {}
    for _method, _path, _path_item, operation in iter_operations():
        for tag in operation.get("tags", ["Untagged"]):
            counts[tag] = counts.get(tag, 0) + 1
    return [
        {"name": name, "operation_count": counts[name]}
        for name in sorted(counts, key=str.lower)
    ]


def _template_regex(template):
    parts = []
    cursor = 0
    for match in re.finditer(r"\{[^{}]+\}", template):
        parts.append(re.escape(template[cursor : match.start()]))
        parts.append(r"[^/]+")
        cursor = match.end()
    parts.append(re.escape(template[cursor:]))
    return re.compile("^" + "".join(parts) + "$")


def normalize_api_path(path):
    value = path.strip()
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc:
        raise CliError(
            "Use an API path, not a full URL",
            code="invalid_path",
            details={"example": "/api/programs/"},
        )
    if parsed.query or parsed.fragment:
        raise CliError(
            "Put query parameters in --query, not in the API path",
            code="invalid_path",
        )
    clean = parsed.path
    if not clean.startswith("/"):
        clean = "/" + clean
    decoded_segments = clean.replace("\\", "/").split("/")
    if (
        "\\" in clean
        or "%" in clean
        or "//" in clean
        or any(ord(char) < 32 or ord(char) > 126 for char in clean)
        or any(segment in (".", "..") for segment in decoded_segments)
    ):
        raise CliError(
            "API path cannot contain traversal, repeated separators, or percent encoding",
            code="invalid_path",
        )
    if not clean.startswith("/api/"):
        raise CliError(
            "Apply API paths must start with /api/",
            code="invalid_path",
            details={"path": clean},
        )
    if not clean.endswith("/"):
        clean += "/"
    return clean


def match_operation(method, path):
    wanted_method = method.upper()
    clean = normalize_api_path(path)
    for current_method, template, path_item, operation in iter_operations():
        if current_method == wanted_method and _template_regex(template).fullmatch(clean):
            return template, path_item, operation
    return None


def _parameters(path_item, operation):
    merged = []
    seen = set()
    for parameter in path_item.get("parameters", []) + operation.get("parameters", []):
        key = (parameter.get("in"), parameter.get("name"))
        if key not in seen:
            merged.append(copy.deepcopy(parameter))
            seen.add(key)
    return merged


def describe_operation(method, path):
    match = match_operation(method, path)
    if not match:
        raise CliError(
            "Operation is not present in the embedded OpenAPI snapshot",
            code="unknown_operation",
            details={"method": method.upper(), "path": normalize_api_path(path)},
        )
    template, path_item, operation = match
    result = operation_record(method.upper(), template, operation)
    result.update(
        {
            "description": operation.get("description", ""),
            "parameters": _parameters(path_item, operation),
            "request_body": operation.get("requestBody"),
            "responses": operation.get("responses", {}),
        }
    )
    return result


def list_schemas(search=None):
    schemas = OPENAPI.get("components", {}).get("schemas", {})
    needle = search.lower() if search else None
    result = []
    for name in sorted(schemas, key=str.lower):
        schema = schemas[name]
        if needle and needle not in name.lower():
            continue
        result.append(
            {
                "name": name,
                "type": schema.get("type", "object" if "properties" in schema else None),
                "property_count": len(schema.get("properties", {})),
                "required": schema.get("required", []),
            }
        )
    return result


def _resolve_refs(value, depth, stack):
    if isinstance(value, list):
        return [_resolve_refs(item, depth, stack) for item in value]
    if not isinstance(value, dict):
        return value
    ref = value.get("$ref")
    prefix = "#/components/schemas/"
    if ref and ref.startswith(prefix) and depth > 0:
        name = ref[len(prefix) :]
        if name in stack:
            return {"$ref": ref, "x-resolution-note": "recursive reference"}
        schemas = OPENAPI.get("components", {}).get("schemas", {})
        target = schemas.get(name)
        if target is not None:
            resolved = _resolve_refs(copy.deepcopy(target), depth - 1, stack + (name,))
            if isinstance(resolved, dict):
                resolved = {"x-schema-name": name, **resolved}
            return resolved
    return {key: _resolve_refs(item, depth, stack) for key, item in value.items()}


def get_schema(name, resolve_depth=0):
    schemas = OPENAPI.get("components", {}).get("schemas", {})
    if name not in schemas:
        matches = [item for item in schemas if item.lower() == name.lower()]
        if len(matches) == 1:
            name = matches[0]
        else:
            raise CliError(
                "Schema is not present in the embedded OpenAPI snapshot",
                code="schema_not_found",
                details={"schema": name},
            )
    schema = copy.deepcopy(schemas[name])
    if resolve_depth:
        schema = _resolve_refs(schema, resolve_depth, (name,))
    return {"name": name, "schema": schema}


def spec_info():
    warnings = [
        "The source defines no operationId values.",
        "The source models list responses as arrays although the documentation describes paginated envelopes.",
        "The source defines security schemes but does not attach them to operations.",
        "Treat schema validation as guidance; inspect live responses and allow additive fields.",
    ]
    return {**OPENAPI_META, "known_limitations": warnings}


def request_schema(method, path):
    description = describe_operation(method, path)
    content = (description.get("request_body") or {}).get("content", {})
    return {
        content_type: media.get("schema", {})
        for content_type, media in content.items()
    }
