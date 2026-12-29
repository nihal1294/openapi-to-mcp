"""Normalize unique schema anchors without reading other documents."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, unquote

from openapi_to_mcp.adapters.document_reference_anchors import DATA_KEYS, MAP_KEYS
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.schema.dialects import _ARRAY, _MAP, _SINGLE

_MAX_NODES = 100_000


def _pointer(pointer: str, key: str) -> str:
    return pointer + "/" + key.replace("~", "~0").replace("/", "~1")


def _schema_roots(spec: dict) -> list[tuple[object, str]]:
    roots: list[tuple[object, str]] = []
    pending: list[tuple[object, str, bool]] = [(spec, "", False)]
    seen: set[int] = set()
    while pending:
        node, pointer, keyed_map = pending.pop()
        if not isinstance(node, (dict, list)) or id(node) in seen:
            continue
        seen.add(id(node))
        if len(seen) > _MAX_NODES:
            raise SpecLoaderError("Schema anchor traversal exceeds the node limit.")
        if isinstance(node, list):
            pending.extend(
                (value, _pointer(pointer, str(i)), False)
                for i, value in enumerate(node)
            )
            continue
        for key, value in node.items():
            if not isinstance(key, str):
                continue
            if not keyed_map and (key in DATA_KEYS or key.startswith("x-")):
                continue
            child_pointer = _pointer(pointer, key)
            if not keyed_map and key == "schema":
                roots.append((value, child_pointer))
            elif not keyed_map and key == "schemas" and isinstance(value, dict):
                roots.extend(
                    (schema, _pointer(child_pointer, name))
                    for name, schema in value.items()
                    if isinstance(name, str)
                )
            else:
                pending.append(
                    (value, child_pointer, key in MAP_KEYS and not keyed_map)
                )
    return roots


def _schema_children(node: dict, pointer: str) -> list[tuple[object, str]]:
    children = [(node[key], _pointer(pointer, key)) for key in _SINGLE if key in node]
    for key in _ARRAY:
        values = node.get(key)
        if isinstance(values, list):
            children.extend(
                (value, _pointer(_pointer(pointer, key), str(i)))
                for i, value in enumerate(values)
            )
    for key in _MAP:
        values = node.get(key)
        if isinstance(values, dict):
            children.extend(
                (value, _pointer(_pointer(pointer, key), name))
                for name, value in values.items()
                if isinstance(name, str)
            )
    return children


def normalize_local_schema_anchors(spec: dict[str, Any]) -> None:  # noqa: C901
    """Normalize unique static anchor references in schema positions in place."""
    version = spec.get("openapi")
    if not isinstance(version, str) or not version.startswith(("3.1.", "3.2.")):
        return
    pending = _schema_roots(spec)
    seen: set[int] = set()
    anchors: dict[str, list[str]] = {}
    references: list[tuple[dict, str]] = []
    identity = False
    while pending:
        node, pointer = pending.pop()
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        if len(seen) > _MAX_NODES:
            raise SpecLoaderError("Schema anchor traversal exceeds the node limit.")
        identity |= "$id" in node
        name = node.get("$anchor")
        if isinstance(name, str):
            anchors.setdefault(name, []).append(pointer)
        ref = node.get("$ref")
        if (
            isinstance(ref, str)
            and ref.startswith("#")
            and not ref.startswith("#/")
            and len(ref) > 1
        ):
            references.append((node, unquote(ref[1:])))
        pending.extend(_schema_children(node, pointer))
    if references and identity:
        raise SpecLoaderError("Schema identity prevents safe local anchor resolution.")
    updates = []
    for node, name in references:
        matches = anchors.get(name, [])
        if len(matches) != 1:
            kind = "Ambiguous" if matches else "Unresolved"
            raise SpecLoaderError(f"{kind} local schema anchor: #{name}")
        updates.append((node, "#" + quote(matches[0], safe="/~")))
    for node, ref in updates:
        node["$ref"] = ref
