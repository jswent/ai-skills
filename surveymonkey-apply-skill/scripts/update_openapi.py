#!/usr/bin/env python3
"""Refresh the checked-in SurveyMonkey Apply OpenAPI snapshot.

The public endpoint serves YAML, so this maintainer-only script requires
PyYAML. Runtime users do not: the generated CLI embeds normalized JSON.
"""

import argparse
import hashlib
import json
import math
import os
import re
import stat
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


DEFAULT_URL = "https://smapply.io/api/openapi.yaml"
ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schema"
GENERATED_MODULE = ROOT / "src" / "smapply_cli" / "_openapi.py"
MAX_SOURCE_BYTES = 64 * 1024 * 1024


def _load_yaml(raw):
    try:
        import yaml
    except ImportError:
        raise SystemExit(
            "PyYAML is required only to refresh the schema: "
            "python3 -m pip install PyYAML"
        )
    class OpenAPILoader(yaml.SafeLoader):
        pass

    # OpenAPI uses YAML 1.2 semantics: only true/false are booleans. PyYAML's
    # default YAML 1.1 resolver incorrectly turns string enum values yes/no
    # into True/False (present in Apply's ReportFilterItem schema).
    OpenAPILoader.yaml_implicit_resolvers = {
        key: list(value)
        for key, value in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    for first, resolvers in list(OpenAPILoader.yaml_implicit_resolvers.items()):
        OpenAPILoader.yaml_implicit_resolvers[first] = [
            item for item in resolvers if item[0] != "tag:yaml.org,2002:bool"
        ]
    OpenAPILoader.add_implicit_resolver(
        "tag:yaml.org,2002:bool",
        re.compile(r"^(?:true|false)$", re.IGNORECASE),
        list("tTfF"),
    )
    document = yaml.load(raw, Loader=OpenAPILoader)
    if not isinstance(document, dict):
        raise SystemExit("OpenAPI source did not contain a mapping")
    return document


def _strip_build_only_extensions(value):
    """Remove large examples that do not change the runtime contract."""
    if isinstance(value, dict):
        return {
            key: _strip_build_only_extensions(item)
            for key, item in value.items()
            if key != "x-code-samples"
        }
    if isinstance(value, list):
        return [_strip_build_only_extensions(item) for item in value]
    return value


def _operation_count(document):
    methods = {"get", "post", "put", "patch", "delete", "head", "options"}
    return sum(
        1
        for path_item in document.get("paths", {}).values()
        for method in path_item
        if method.lower() in methods
    )


def _validate(document):
    version = str(document.get("openapi", ""))
    if not version.startswith("3."):
        raise SystemExit("Expected an OpenAPI 3.x document, got %r" % version)
    if not document.get("paths"):
        raise SystemExit("OpenAPI document has no paths")
    schemas = document.get("components", {}).get("schemas", {})
    if not schemas:
        raise SystemExit("OpenAPI document has no component schemas")
    try:
        json.dumps(document, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise SystemExit("OpenAPI document is not safe JSON: %s" % exc)


def _validate_public_source_url(value):
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
        port = parts.port
    except (TypeError, ValueError) as exc:
        raise SystemExit("Invalid OpenAPI source URL: %s" % exc)
    if (
        parts.scheme.lower() != "https"
        or not hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or any(char.isspace() or ord(char) < 32 for char in hostname)
        or port is not None and not 1 <= port <= 65535
    ):
        raise SystemExit(
            "OpenAPI source/provenance URL must be credential-free HTTPS without a query or fragment"
        )
    return urlunsplit(("https", parts.netloc.lower(), parts.path, "", ""))


def _read_limited(handle):
    raw = handle.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise SystemExit("OpenAPI source exceeds the 64 MiB safety limit")
    return raw


def _read_source(args):
    if args.input:
        with Path(args.input).open("rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise SystemExit("OpenAPI --input must be a regular file")
            return _read_limited(handle)
    request = urllib.request.Request(
        args.url,
        headers={"Accept": "application/yaml, text/yaml, text/plain"},
    )
    with urllib.request.urlopen(request, timeout=args.timeout) as response:
        return _read_limited(response)


def _write_generated_module(document, metadata):
    compact_document = json.dumps(
        document, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    compact_metadata = json.dumps(
        metadata, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    module = (
        '"""Generated OpenAPI snapshot. Do not edit by hand."""\n'
        "import json\n\n"
        "OPENAPI = json.loads(" + repr(compact_document) + ")\n"
        "OPENAPI_META = json.loads(" + repr(compact_metadata) + ")\n"
    )
    GENERATED_MODULE.parent.mkdir(parents=True, exist_ok=True)
    GENERATED_MODULE.write_text(module)


def update(args):
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.timeout > 300:
        raise SystemExit("--timeout must be in (0, 300] seconds")
    args.url = _validate_public_source_url(args.url)
    source_url = _validate_public_source_url(args.source_url or args.url)
    raw = _read_source(args)
    document = _strip_build_only_extensions(_load_yaml(raw))
    _validate(document)

    retrieved_at = args.retrieved_at or datetime.now(timezone.utc).replace(
        microsecond=0
    ).isoformat().replace("+00:00", "Z")
    schemas = document["components"]["schemas"]
    metadata = {
        "api_title": document.get("info", {}).get("title"),
        "api_version": str(document.get("info", {}).get("version", "")),
        "openapi_version": str(document.get("openapi", "")),
        "operation_count": _operation_count(document),
        "path_count": len(document["paths"]),
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "retrieved_at": retrieved_at,
        "schema_count": len(schemas),
        "source_url": source_url,
    }

    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    (SCHEMA_DIR / "openapi.json").write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    (SCHEMA_DIR / "provenance.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    _write_generated_module(document, metadata)
    print(json.dumps(metadata, indent=2, sort_keys=True))


def build_parser():
    parser = argparse.ArgumentParser(
        description="Refresh the SurveyMonkey Apply OpenAPI snapshot"
    )
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument(
        "--input", help="Read a previously downloaded YAML file instead of the network"
    )
    parser.add_argument(
        "--source-url",
        help="Provenance URL when --input was downloaded from somewhere else",
    )
    parser.add_argument(
        "--retrieved-at", help="Stable ISO-8601 retrieval time for an imported snapshot"
    )
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser


def main():
    update(build_parser().parse_args())


if __name__ == "__main__":
    main()
