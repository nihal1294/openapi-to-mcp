"""Normalize individual multipart fields."""

from __future__ import annotations

import copy
from typing import Any

from openapi_to_mcp.common.media_charset import parse_request_media_type
from openapi_to_mcp.common.multipart_support import (
    MAX_BINARY_BYTES,
    MultipartError,
    _encoded_field,
    _field_type,
    _headers,
    _resolve_schema,
)


def _field(  # noqa: C901, PLR0912, PLR0915
    spec: dict[str, Any], source: object, encoding: object, *, array_item: bool = False
) -> tuple[dict, dict]:
    schema = _resolve_schema(spec, source)
    if not isinstance(encoding, dict) or set(encoding) - {
        "contentType",
        "headers",
        "prefixEncoding",
        "itemEncoding",
        "style",
        "explode",
        "allowReserved",
    }:
        raise MultipartError("Unsupported multipart encoding.")
    if any(
        k in schema for k in ("allOf", "oneOf", "anyOf", "not", "if", "then", "else")
    ):
        raise MultipartError("Composed multipart fields are unsupported.")
    legacy = str(spec.get("openapi", "")).startswith("3.0.")
    kind, nullable = _field_type(schema, legacy=legacy)
    encoded = _encoded_field(schema, kind, legacy=legacy)
    binary = kind is None or (
        legacy and kind == "string" and schema.get("format") == "binary"
    )
    if not binary and kind not in {
        "string",
        "integer",
        "number",
        "boolean",
        "object",
        "array",
    }:
        raise MultipartError("Multipart fields require an explicit supported type.")
    styled = any(key in encoding for key in ("style", "explode", "allowReserved"))
    if styled:
        if (
            binary
            or encoded
            or kind not in {"string", "integer", "number", "boolean"}
            or encoding.get("style", "form") != "form"
            or any(
                key in encoding and not isinstance(encoding[key], bool)
                for key in ("explode", "allowReserved")
            )
        ):
            raise MultipartError("Unsupported multipart styled field.")
        encoding = {
            key: value for key, value in encoding.items() if key != "contentType"
        }
    nested = (
        isinstance(encoding.get("contentType"), str)
        and encoding["contentType"].lower() == "multipart/mixed"
    )
    if not binary and kind == "array" and not array_item:
        if nullable or "prefixItems" in schema:
            raise MultipartError(
                "Repeated multipart arrays cannot be nullable or positional."
            )
        item_schema, item = _field(spec, schema.get("items"), encoding, array_item=True)
        if item["kind"] == "array":
            raise MultipartError("Nested multipart arrays are unsupported.")
        projection = copy.deepcopy(schema)
        projection["items"] = item_schema
        return projection, {"kind": "array", "item": item}
    if nested:
        if nullable:
            raise MultipartError("Nested multipart arrays cannot be nullable.")
        if not array_item or kind != "array":
            raise MultipartError("Nested multipart/mixed requires an array item.")
        prefixes = schema.get("prefixItems", [])
        prefix_encodings = encoding.get("prefixEncoding", [])
        if (
            not isinstance(prefixes, list)
            or not isinstance(prefix_encodings, list)
            or len(prefix_encodings) > len(prefixes)
        ):
            raise MultipartError("Invalid nested positional encodings.")
        projection = copy.deepcopy(schema)
        projection["prefixItems"] = []
        children = []
        for index, child in enumerate(prefixes):
            child_schema, child_meta = _field(
                spec,
                child,
                prefix_encodings[index] if index < len(prefix_encodings) else {},
                array_item=True,
            )
            if child_meta["kind"] in {"array", "nested"}:
                raise MultipartError("Only one multipart nesting level is supported.")
            projection["prefixItems"].append(child_schema)
            children.append(child_meta)
        item = None
        if schema.get("items") is not False:
            if not isinstance(schema.get("items"), dict):
                raise MultipartError("Nested multipart needs a bounded item schema.")
            projection["items"], item = _field(
                spec, schema["items"], encoding.get("itemEncoding", {}), array_item=True
            )
            if item["kind"] in {"array", "nested"}:
                raise MultipartError("Only one multipart nesting level is supported.")
        elif "itemEncoding" in encoding:
            raise MultipartError("itemEncoding needs an item schema.")
        return projection, {
            "kind": "nested",
            "contentType": "multipart/mixed",
            "headers": _headers(spec, encoding.get("headers", {})),
            "prefix": children,
            "item": item,
        }
    if any(key in encoding for key in ("prefixEncoding", "itemEncoding")):
        raise MultipartError("Nested encodings require multipart/mixed.")
    if array_item and kind == "array":
        raise MultipartError("Nested multipart arrays need multipart/mixed.")
    default_type = "application/json" if kind == "object" else "text/plain"
    if binary or encoded:
        default_type = "application/octet-stream"
    content_type = encoding.get("contentType", default_type)
    if not isinstance(content_type, str):
        raise MultipartError("Part content type must be a single concrete media type.")
    try:
        essence = parse_request_media_type(
            content_type.strip(), utf8=not (binary or encoded)
        )
    except ValueError as exc:
        raise MultipartError(f"Unsupported part content type: {exc}") from exc
    if not binary and kind == "object" and essence != "application/json":
        raise MultipartError("Multipart objects require application/json.")
    if (
        not binary
        and not encoded
        and kind != "object"
        and essence not in {"text/plain", "application/json"}
    ):
        raise MultipartError(
            "Multipart scalar parts require text/plain or application/json."
        )
    if nullable and (essence != "application/json" or binary or encoded or styled):
        raise MultipartError("Nullable multipart values require JSON part encoding.")
    headers = _headers(spec, encoding.get("headers", {}))
    if encoded:
        if any(name.lower() == "content-transfer-encoding" for name in headers):
            raise MultipartError(
                "Content-Transfer-Encoding is derived from contentEncoding."
            )
        headers["Content-Transfer-Encoding"] = "base64"
    if binary:
        if set(schema) - {
            "type",
            "format",
            "contentEncoding",
            "contentMediaType",
            "title",
            "description",
            "deprecated",
            "readOnly",
            "writeOnly",
            "example",
            "examples",
        }:
            raise MultipartError("Binary schema constraints are unsupported.")
        projected = {
            "type": "object",
            "properties": {
                "base64": {
                    "type": "string",
                    "maxLength": 4 * ((MAX_BINARY_BYTES + 2) // 3),
                },
                "filename": {"type": "string", "minLength": 1, "maxLength": 255},
            },
            "required": ["base64"],
            "additionalProperties": False,
        }
    else:
        projected = copy.deepcopy(schema)
    return projected, {
        "kind": "binary" if binary else "encoded" if encoded else kind,
        "contentType": content_type.strip(),
        "headers": headers,
        **({"nullable": True} if nullable else {}),
    }
