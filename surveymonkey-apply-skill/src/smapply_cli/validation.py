"""Conservative runtime checks over Apply's imperfect request schemas."""

from ._openapi import OPENAPI
from .spec import match_operation


VERIFIED_REQUIRED = {
    ("POST", "/api/reportsjobs/"): ("id", "format"),
}
ENUM_ADDITIONS = {
    # Upstream prose documents Trashed=4, but ApplicationPost's enum stops at 3.
    ("ApplicationPost", "state"): (4,),
}


def _schema_name(ref):
    prefix = "#/components/schemas/"
    return ref[len(prefix) :] if ref and ref.startswith(prefix) else None


def _resolve(schema):
    ref = schema.get("$ref") if isinstance(schema, dict) else None
    name = _schema_name(ref)
    if name:
        target = OPENAPI.get("components", {}).get("schemas", {}).get(name)
        if target is not None:
            return target, name
    return schema, None


def _json_type_matches(value, expected):
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def _validate(value, schema, location, errors, warnings, root_name=None, depth=0):
    if depth > 20 or not isinstance(schema, dict):
        return
    schema, resolved_name = _resolve(schema)
    root_name = resolved_name or root_name
    if value is None and schema.get("nullable"):
        return

    variants = schema.get("oneOf") or schema.get("anyOf")
    if variants:
        variant_results = []
        for variant in variants:
            candidate_errors = []
            candidate_warnings = []
            _validate(
                value,
                variant,
                location,
                candidate_errors,
                candidate_warnings,
                root_name,
                depth + 1,
            )
            variant_results.append((candidate_errors, candidate_warnings))
        valid = [item for item in variant_results if not item[0]]
        if valid:
            warnings.extend(valid[0][1])
            return
        errors.append({"path": location, "message": "value matches no declared schema variant"})
        return

    expected = schema.get("type")
    if not expected and "properties" in schema:
        expected = "object"
    if expected and not _json_type_matches(value, expected):
        errors.append(
            {
                "path": location,
                "message": "expected %s, got %s" % (expected, type(value).__name__),
            }
        )
        return

    enum = schema.get("enum")
    if enum is not None:
        additions = ENUM_ADDITIONS.get((root_name, location.rsplit(".", 1)[-1]), ())
        if value not in list(enum) + list(additions):
            errors.append(
                {
                    "path": location,
                    "message": "value is outside the documented enum",
                    "allowed": list(enum) + list(additions),
                }
            )

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for required in schema.get("required", []):
            if required not in value:
                errors.append(
                    {"path": location + "." + required, "message": "required property is missing"}
                )
        for key, item in value.items():
            if key in properties:
                _validate(
                    item,
                    properties[key],
                    location + "." + key,
                    errors,
                    warnings,
                    root_name,
                    depth + 1,
                )
            elif properties and not schema.get("additionalProperties"):
                warnings.append(
                    {
                        "path": location + "." + key,
                        "message": "property is absent from the incomplete OpenAPI schema",
                    }
                )
    elif isinstance(value, list) and schema.get("items"):
        for index, item in enumerate(value):
            _validate(
                item,
                schema["items"],
                "%s[%s]" % (location, index),
                errors,
                warnings,
                root_name,
                depth + 1,
            )


def _media_type(value):
    return value.split(";", 1)[0].strip().lower() if value else None


def validate_request_body(
    method,
    path,
    json_body,
    body_present,
    json_body_present=False,
    content_type=None,
):
    match = match_operation(method, path)
    if not match:
        return None
    template, _path_item, operation = match
    request_body = operation.get("requestBody") or {}
    content = request_body.get("content", {})
    errors = []
    warnings = []
    if request_body.get("required") and not body_present:
        errors.append({"path": "$", "message": "request body is required"})
    if body_present and not content:
        errors.append(
            {
                "path": "$",
                "message": "operation does not declare a request body",
            }
        )

    selected_media_type = _media_type(content_type)
    if selected_media_type is None and json_body_present:
        selected_media_type = "application/json"
    declared_media_types = sorted(content)
    if body_present and declared_media_types and selected_media_type not in content:
        mismatch = {
            "path": "$content_type",
            "message": "request media type is absent from the embedded operation",
            "selected": selected_media_type,
            "declared": declared_media_types,
        }
        if (
            selected_media_type == "multipart/form-data"
            and "application/octet-stream" in content
        ):
            mismatch["message"] += "; Apply's upload prose and OpenAPI disagree"
            warnings.append(mismatch)
        else:
            errors.append(mismatch)

    schema = (content.get("application/json") or {}).get("schema")
    schema_ref = _schema_name(schema.get("$ref")) if isinstance(schema, dict) else None
    if json_body_present:
        if not schema:
            warnings.append(
                {"path": "$", "message": "operation does not declare an application/json body"}
            )
        else:
            _validate(json_body, schema, "$", errors, warnings)
        for required in VERIFIED_REQUIRED.get((method.upper(), template), ()):
            if not isinstance(json_body, dict) or required not in json_body:
                errors.append(
                    {"path": "$." + required, "message": "required by documented workflow"}
                )
    return {
        "schema": schema_ref,
        "errors": errors,
        "warnings": warnings,
        "advisory": (
            "Apply's OpenAPI contract is incomplete; validation checks declared types/enums "
            "and a small verified overlay but does not prove server acceptance"
        ),
    }
