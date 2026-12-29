"""Shared multipart normalization helpers."""

from __future__ import annotations

import re
from typing import Any

from openapi_to_mcp.common.form_media import FormMediaError, resolve_local

ASCII_MIN = 32
ASCII_MAX = 126
MAX_BINARY_BYTES = 5 * 1024 * 1024
_TOKEN = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_MEDIA = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+/[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_HEADER_SCHEMA_ANNOTATIONS = frozenset(
    {
        "title",
        "description",
        "default",
        "example",
        "examples",
        "deprecated",
        "readOnly",
        "writeOnly",
        "$comment",
        "externalDocs",
    }
)


class MultipartError(ValueError):
    """A multipart definition is outside the supported subset."""


def _resolve(spec: dict[str, Any], node: object) -> dict[str, Any]:
    try:
        return resolve_local(spec, node)
    except FormMediaError as exc:
        raise MultipartError(str(exc)) from exc


def _resolve_schema(spec: dict[str, Any], node: object) -> dict[str, Any]:
    """Resolve schema references only when each reference has no siblings."""
    try:
        return resolve_local(spec, node, form_schema_mode="composed")
    except FormMediaError as exc:
        raise MultipartError(f"Unsupported multipart schema reference: {exc}") from exc


def _headers(spec: dict[str, Any], value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise MultipartError("Invalid part headers.")
    result: dict[str, str] = {}
    for name, header in value.items():
        if isinstance(name, str) and name.lower() == "content-type":
            continue
        if (
            not isinstance(name, str)
            or not _TOKEN.fullmatch(name)
            or name.lower()
            in {
                "content-disposition",
                "content-transfer-encoding",
                "content-length",
                "transfer-encoding",
            }
        ):
            raise MultipartError("Unsupported part header name.")
        if any(existing.lower() == name.lower() for existing in result):
            raise MultipartError("Duplicate part header name.")
        resolved = _resolve_schema(spec, header)
        if "content" in resolved:
            raise MultipartError("Part headers require a schema, not content.")
        schema = _resolve_schema(spec, resolved.get("schema"))
        if set(schema) - _HEADER_SCHEMA_ANNOTATIONS - {"type", "const"}:
            raise MultipartError("Part header schema contains unsupported assertions.")
        constant = schema.get("const")
        if (
            schema.get("type") != "string"
            or not isinstance(constant, str)
            or any(ord(c) < ASCII_MIN or ord(c) > ASCII_MAX for c in constant)
        ):
            raise MultipartError("Part headers require a printable constant string.")
        result[name] = constant
    return result


def _field_type(schema: dict[str, Any], *, legacy: bool) -> tuple[str | None, bool]:
    kind = schema.get("type")
    if legacy and "nullable" in schema and not isinstance(schema["nullable"], bool):
        raise MultipartError("Invalid multipart nullable flag.")
    nullable = legacy and schema.get("nullable") is True
    if isinstance(kind, list):
        if legacy or len(kind) != 2 or kind.count("null") != 1:  # noqa: PLR2004
            raise MultipartError(
                "Multipart fields require one supported non-null type."
            )
        kind = next(value for value in kind if value != "null")
        nullable = True
    if kind is not None and not isinstance(kind, str):
        raise MultipartError("Invalid multipart field type.")
    return kind, nullable


def _encoded_field(schema: dict[str, Any], kind: str | None, *, legacy: bool) -> bool:
    encoded = schema.get("contentEncoding") == "base64" or (
        legacy and schema.get("format") == "byte"
    )
    if "contentEncoding" in schema and not encoded:
        raise MultipartError("Only base64 contentEncoding is supported.")
    if encoded and kind != "string":
        raise MultipartError("Encoded multipart parts require type string.")
    return encoded
