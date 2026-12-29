"""Classify document children by reference semantics."""

from __future__ import annotations

from typing import Any

from openapi_to_mcp.schema.dialects import _ARRAY, _MAP, _SINGLE

DATA_KEYS = {"example", "default", "enum", "const", "examples"}
IDENTITY_KEYS = {
    "$id",
    "$dynamicAnchor",
    "$dynamicRef",
    "$recursiveRef",
    "$recursiveAnchor",
}
MAP_KEYS = {
    "properties",
    "patternProperties",
    "$defs",
    "definitions",
    "dependentSchemas",
    "schemas",
    "parameters",
    "responses",
    "requestBodies",
    "headers",
    "securitySchemes",
    "callbacks",
    "pathItems",
    "mediaTypes",
    "links",
    "content",
    "paths",
    "webhooks",
    "additionalOperations",
}

_OBJECT_KEYS = MAP_KEYS | {
    "components",
    "schema",
    "itemSchema",
    "prefixEncoding",
    "itemEncoding",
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


def is_openapi_document(document: object) -> bool:
    """Distinguish an OpenAPI document from a schema with custom annotations."""
    if not isinstance(document, dict) or not isinstance(document.get("info"), dict):
        return False
    version = document.get("openapi")
    return (
        isinstance(version, str) and version.startswith(("3.0.", "3.1.", "3.2."))
    ) or document.get("swagger") == "2.0"


def children(node: dict[str, Any], role: str) -> list[tuple[object, str]]:
    """Return only reference-bearing children, with their semantic context."""
    if role == "schema":
        return _schema_children(node)
    return [(value, child_role) for _, value, child_role in named_children(node, role)]


def named_children(  # noqa: C901, PLR0912
    node: dict[str, Any], role: str
) -> list[tuple[str, object, str]]:
    """Retain pointer tokens while traversing OpenAPI structural fields."""
    if role in {"map", "schema_map", "link_map", "callback_map"}:
        child_role = {
            "map": "object",
            "schema_map": "schema",
            "link_map": "link",
            "callback_map": "callback",
        }[role]
        return [
            (name, value, child_role)
            for name, value in node.items()
            if isinstance(name, str)
        ]
    if role == "paths_map":
        return [
            (key, value, "object")
            for key, value in node.items()
            if isinstance(key, str) and key.startswith("/")
        ]
    if role == "callback":
        return [
            (key, value, "object")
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
        if key in {"schema", "itemSchema"}:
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
        result.append((key, value, child_role))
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
