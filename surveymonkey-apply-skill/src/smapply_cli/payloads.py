"""Request-body helpers for file and CSV endpoints."""

import mimetypes
import hashlib
import os
import re
import stat
import urllib.parse
from pathlib import Path

from .errors import CliError


MULTIPART_FIELD_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")
MAX_BUFFERED_FILE_BYTES = 256 * 1024 * 1024
READ_CHUNK_BYTES = 64 * 1024


def read_body_file(path, max_bytes=None):
    if max_bytes is None:
        max_bytes = MAX_BUFFERED_FILE_BYTES
    try:
        with Path(path).open("rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise CliError(
                    "Request input must be a regular file",
                    code="invalid_file",
                    details={"path": str(path)},
                )
            if info.st_size > max_bytes:
                raise CliError(
                    "Request input exceeds the buffered upload limit",
                    code="file_too_large",
                    details={
                        "path": str(path),
                        "bytes": info.st_size,
                        "max_bytes": max_bytes,
                    },
                )
            chunks = []
            total = 0
            while True:
                chunk = handle.read(READ_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise CliError(
                        "Request input grew beyond the buffered upload limit",
                        code="file_too_large",
                        details={"path": str(path), "max_bytes": max_bytes},
                    )
                chunks.append(chunk)
            return b"".join(chunks)
    except CliError:
        raise
    except OSError as exc:
        raise CliError(
            "Could not read request body file",
            code="file_error",
            details={"path": str(path), "reason": str(exc)},
        )


def encode_multipart_file(value):
    if "=" not in value:
        raise CliError(
            "--multipart-file must use FIELD=PATH syntax",
            code="invalid_multipart",
        )
    field, raw_path = value.split("=", 1)
    field = field.strip()
    if not MULTIPART_FIELD_RE.fullmatch(field) or not raw_path:
        raise CliError(
            "Invalid multipart field or path",
            code="invalid_multipart",
            details={"field": field or None},
        )
    path = Path(raw_path).expanduser()
    data = read_body_file(path)
    filename = path.name
    if not filename or any(ord(char) < 32 or ord(char) == 127 for char in filename):
        raise CliError("Invalid multipart filename", code="invalid_multipart")
    fallback = "".join(
        char if 32 <= ord(char) < 127 and char not in ('"', "\\") else "_"
        for char in filename
    )
    encoded_filename = urllib.parse.quote(filename.encode("utf-8"))
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    source_sha256 = hashlib.sha256(data).hexdigest()
    seed = (field + "\0" + filename + "\0" + source_sha256).encode("utf-8")
    counter = 0
    while True:
        candidate = hashlib.sha256(seed + str(counter).encode("ascii")).hexdigest()[:32]
        boundary = "----smapply-" + candidate
        if boundary.encode("ascii") not in data:
            break
        counter += 1
    prefix = (
        "--{boundary}\r\n"
        'Content-Disposition: form-data; name="{field}"; filename="{fallback}"; '
        "filename*=UTF-8''{encoded}\r\n"
        "Content-Type: {content_type}\r\n\r\n"
    ).format(
        boundary=boundary,
        field=field,
        fallback=fallback,
        encoded=encoded_filename,
        content_type=content_type,
    )
    body = prefix.encode("ascii") + data + ("\r\n--%s--\r\n" % boundary).encode("ascii")
    return (
        body,
        "multipart/form-data; boundary=" + boundary,
        {
            "field": field,
            "source_file_bytes": len(data),
            "source_file_sha256": source_sha256,
        },
    )
