"""Validate media parameters for generated request bodies."""

from __future__ import annotations

import re

_MEDIA_TOKEN = r"[!#$%&'*+.^_`|~0-9A-Za-z-]+"  # noqa: S105
_HEAD = re.compile(rf"\s*({_MEDIA_TOKEN})/({_MEDIA_TOKEN})")
_PARAMETER = re.compile(
    rf'\s*;\s*({_MEDIA_TOKEN})\s*=\s*({_MEDIA_TOKEN}|"(?:[\x20\x21\x23-\x5b\x5d-\x7e]|\\[\x20-\x7e])*")'
)


def parse_request_media_type(value: str, *, utf8: bool = False) -> str:
    """Return a media essence, rejecting malformed or unsupported charset parameters."""
    if any(char < " " or char > "~" for char in value):
        raise ValueError("Invalid request media type.")
    head = _HEAD.match(value)
    if not head:
        raise ValueError("Invalid request media type.")
    position = head.end()
    seen_charset = False
    while value[position:].strip():
        parameter = _PARAMETER.match(value, position)
        if not parameter:
            raise ValueError("Malformed request media parameter.")
        name, raw = parameter.groups()
        if name.lower() == "charset":
            if seen_charset:
                raise ValueError("Duplicate request charset parameter.")
            seen_charset = True
            charset = re.sub(r"\\(.)", r"\1", raw[1:-1]) if raw.startswith('"') else raw
            if not charset:
                raise ValueError("Malformed request charset parameter.")
            if utf8 and charset.lower() != "utf-8":
                raise ValueError("Request charset must be UTF-8.")
        position = parameter.end()
    return f"{head.group(1).lower()}/{head.group(2).lower()}"
