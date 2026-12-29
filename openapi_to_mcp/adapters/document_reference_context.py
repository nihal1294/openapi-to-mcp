"""Classify document children by reference semantics."""

from __future__ import annotations

from typing import Any

from openapi_to_mcp.adapters.document_reference_anchors import DATA_KEYS, MAP_KEYS
from openapi_to_mcp.schema.dialects import _ARRAY, _MAP, _SINGLE

_OBJECT_KEYS = MAP_KEYS | {
    "components",
    "schema",
    "requestBody",
    "encoding",
    "items",
    "get",
    "post",
    "put",
    "delete",
    "patch",
    "options",
    "head",
    "trace",
    "query",
}


def children(node: dict[str, Any], role: str) -> list[tuple[object, str]]:  # noqa: C901, PLR0912
    """Return only reference-bearing children, with their semantic context."""
    if role == "schema":
        return _schema_children(node)
    if role in {"map", "schema_map", "link_map", "callback_map"}:
        child_role = {
            "map": "object",
            "schema_map": "schema",
            "link_map": "link",
            "callback_map": "callback",
        }[role]
        return [(value, child_role) for value in node.values()]
    if role == "paths_map":
        return [
            (value, "object")
            for key, value in node.items()
            if isinstance(key, str) and key.startswith("/")
        ]
    if role == "callback":
        return [
            (value, "object")
            for key, value in node.items()
            if isinstance(key, str) and key != "$ref" and not key.startswith("x-")
        ]
    result = []
    for key, value in node.items():
        if not isinstance(key, str) or key in DATA_KEYS or key.startswith("x-"):
            continue
        if role == "link" and key in {"parameters", "requestBody"}:
            continue
        if key not in _OBJECT_KEYS:
            continue
        if key == "schema":
            child_role = "schema"
        elif key in {"schemas", "definitions"}:
            child_role = "schema_map"
        elif key == "links":
            child_role = "link_map"
        elif key == "paths":
            child_role = "paths_map"
        elif key == "callbacks":
            child_role = "callback_map"
        elif key in MAP_KEYS or key == "encoding":
            child_role = "map"
        else:
            child_role = "object"
        result.append((value, child_role))
    return result


def _schema_children(node: dict[str, Any]) -> list[tuple[object, str]]:
    result = [(node[key], "schema") for key in _SINGLE if key in node]
    for key in _ARRAY:
        values = node.get(key)
        if isinstance(values, list):
            result.extend((value, "schema") for value in values)
    result.extend(
        (node[key], "schema_map")
        for key in _MAP - {"$defs", "definitions"}
        if key in node
    )
    return result
