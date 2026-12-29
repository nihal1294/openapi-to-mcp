"""Normalize the supported multipart/form-data request representation."""

from __future__ import annotations

import copy
from typing import Any

from openapi_to_mcp.common.multipart_field import _field
from openapi_to_mcp.common.multipart_support import (
    ASCII_MAX,
    ASCII_MIN,
    MAX_BINARY_BYTES,
    MultipartError,
    _resolve,
    _resolve_schema,
)


def normalize_multipart(spec: dict[str, Any], media: object) -> tuple[dict, dict]:
    """Return a JSON-compatible input schema and static multipart encoding metadata.

    Binary fields are objects containing base64 data and an optional filename.
    """
    resolved = _resolve(spec, media)
    if any(k in resolved for k in ("prefixEncoding", "itemEncoding", "itemSchema")):
        raise MultipartError("Positional multipart encoding is unsupported.")
    schema = _resolve_schema(spec, resolved.get("schema"))
    if (
        str(spec.get("openapi", "")).startswith("3.0.")
        and schema.get("nullable") is True
    ):
        raise MultipartError("Multipart root cannot be nullable.")
    if schema.get("type") != "object" or any(
        k in schema
        for k in (
            "allOf",
            "anyOf",
            "oneOf",
            "not",
            "patternProperties",
            "dependentSchemas",
            "if",
            "then",
            "else",
        )
    ):
        raise MultipartError("Multipart form data requires a simple object schema.")
    props = schema.get("properties", {})
    encodings = resolved.get("encoding", {})
    if (
        not isinstance(props, dict)
        or not isinstance(encodings, dict)
        or set(encodings) - set(props)
    ):
        raise MultipartError("Invalid multipart properties or encodings.")
    if schema.get("additionalProperties") not in (None, False):
        raise MultipartError("Multipart additional properties are unsupported.")
    projected = copy.deepcopy(schema)
    projected["properties"] = {}
    projected["additionalProperties"] = False
    fields = {}
    for name, field in props.items():
        if (
            not isinstance(name, str)
            or not name
            or any(
                ord(c) < ASCII_MIN or ord(c) > ASCII_MAX or c in '/\\"' for c in name
            )
        ):
            raise MultipartError("Unsafe multipart field name.")
        projected["properties"][name], fields[name] = _field(
            spec, field, encodings.get(name, {})
        )
    return projected, {"fields": fields, "maxBytes": MAX_BINARY_BYTES}
