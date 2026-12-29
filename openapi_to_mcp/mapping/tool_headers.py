"""Explicit, validated mappings from input properties to MCP routing headers."""

from __future__ import annotations

import re
from typing import Any

from openapi_to_mcp.common.exceptions import MappingError

_TOKEN = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_SENSITIVE = re.compile(
    r"(?i)(authorization|cookie|password|passwd|secret|token|credential|api[-_]?key|session)"
)
_SAFE_INTEGER = 2**53 - 1


def _fail() -> None:
    raise MappingError("Invalid or unsafe x-mcp-headers mapping.")


def _integer_is_safe(schema: dict[str, Any]) -> bool:
    values = [schema["const"]] if "const" in schema else schema.get("enum")
    if isinstance(values, list) and values:
        return all(
            type(value) is int and abs(value) <= _SAFE_INTEGER for value in values
        )
    minimum, maximum = schema.get("minimum"), schema.get("maximum")
    return (
        type(minimum) is int
        and type(maximum) is int
        and minimum >= -_SAFE_INTEGER
        and maximum <= _SAFE_INTEGER
    )


def apply_tool_headers(  # noqa: C901, PLR0912
    input_schema: dict[str, Any],
    mapping: object,
    parameters: list[dict[str, Any]],
    security_schemes: dict[str, dict[str, Any]],
) -> None:
    """Attach approved x-mcp-header names to direct or nested properties.

    Mapping keys are top-level property names or JSON Pointers of property
    names. Reject ambiguous schemas and credentials before mutating the schema.
    """
    if mapping is None:
        return
    if not isinstance(mapping, dict):
        _fail()
    credentials = {
        item.get("name", "").casefold()
        for item in security_schemes.values()
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    credentials.update(
        param["name"].casefold()
        for param in parameters
        if param.get("in") == "header"
        and isinstance(param.get("name"), str)
        and _SENSITIVE.search(param["name"])
    )
    pending: list[tuple[dict[str, Any], str]] = []
    used: set[str] = set()
    targets: set[int] = set()
    for raw_path, header in mapping.items():
        if (
            not isinstance(raw_path, str)
            or not isinstance(header, str)
            or not _TOKEN.fullmatch(header)
            or _SENSITIVE.search(header)
        ):
            _fail()
        parts = raw_path[1:].split("/") if raw_path.startswith("/") else [raw_path]
        if any(not part or re.search(r"~(?![01])", part) for part in parts):
            _fail()
        parts = [part.replace("~1", "/").replace("~0", "~") for part in parts]
        if any(
            _SENSITIVE.search(part) or part.casefold() in credentials for part in parts
        ):
            _fail()
        node = input_schema
        for part in parts:
            if any(
                key in node
                for key in (
                    "$ref",
                    "allOf",
                    "anyOf",
                    "oneOf",
                    "if",
                    "then",
                    "else",
                    "not",
                )
            ):
                _fail()
            properties = node.get("properties")
            if not isinstance(properties, dict) or not isinstance(
                properties.get(part), dict
            ):
                _fail()
            node = properties[part]
        if any(
            key in node
            for key in ("$ref", "allOf", "anyOf", "oneOf", "if", "then", "else", "not")
        ):
            _fail()
        if (
            node.get("type") not in ("string", "integer", "boolean")
            or node.get("format") == "password"
            or node.get("writeOnly") is True
        ):
            _fail()
        if node["type"] == "integer" and not _integer_is_safe(node):
            _fail()
        if header.casefold() in used or id(node) in targets or "x-mcp-header" in node:
            _fail()
        used.add(header.casefold())
        targets.add(id(node))
        pending.append((node, header))
    for node, header in pending:
        node["x-mcp-header"] = header
