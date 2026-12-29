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


class MultipartError(ValueError):
    """A multipart definition is outside the supported subset."""


def _resolve(spec: dict[str, Any], node: object) -> dict[str, Any]:
    try:
        return resolve_local(spec, node)
    except FormMediaError as exc:
        raise MultipartError(str(exc)) from exc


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
                "content-length",
                "transfer-encoding",
            }
        ):
            raise MultipartError("Unsupported part header name.")
        if any(existing.lower() == name.lower() for existing in result):
            raise MultipartError("Duplicate part header name.")
        resolved = _resolve(spec, header)
        schema = _resolve(spec, resolved.get("schema"))
        constant = schema.get("const")
        if (
            schema.get("type") != "string"
            or not isinstance(constant, str)
            or any(ord(c) < ASCII_MIN or ord(c) > ASCII_MAX for c in constant)
        ):
            raise MultipartError("Part headers require a printable constant string.")
        result[name] = constant
    return result
