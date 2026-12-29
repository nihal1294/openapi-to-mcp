"""Normalize unique schema anchors without reading other documents."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import quote, unquote

from openapi_to_mcp.adapters.document_reference_context import named_children
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.schema.dialects import _ARRAY, _MAP, _SINGLE

if TYPE_CHECKING:
    from collections.abc import Iterator

_MAX_NODES = 100_000


def _pointer(pointer: str, key: str) -> str:
    return pointer + "/" + key.replace("~", "~0").replace("/", "~1")


def _schema_roots(spec: dict) -> list[tuple[object, str]]:
    roots: list[tuple[object, str]] = []
    pending: list[tuple[object, str, str]] = [(spec, "", "object")]
    seen: set[tuple[int, str]] = set()
    while pending:
        node, pointer, role = pending.pop()
        if not isinstance(node, (dict, list)) or (id(node), role) in seen:
            continue
        seen.add((id(node), role))
        if len(seen) > _MAX_NODES:
            raise SpecLoaderError("Schema anchor traversal exceeds the node limit.")
        if role == "schema":
            roots.append((node, pointer))
        elif isinstance(node, list):
            element_role = "object" if role == "map" else role
            pending.extend(
                (value, _pointer(pointer, str(i)), element_role)
                for i, value in enumerate(node)
            )
        else:
            pending.extend(
                (value, _pointer(pointer, key), child_role)
                for key, value, child_role in named_children(node, role)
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


def schema_nodes(spec: dict[str, Any]) -> Iterator[tuple[dict, str]]:
    """Yield actual Schema Objects without interpreting instance values."""
    pending = _schema_roots(spec)
    seen: set[int] = set()
    while pending:
        node, pointer = pending.pop()
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        if len(seen) > _MAX_NODES:
            raise SpecLoaderError("Schema anchor traversal exceeds the node limit.")
        yield node, pointer
        pending.extend(_schema_children(node, pointer))


def normalize_local_schema_anchors(spec: dict[str, Any]) -> None:
    """Normalize unique static anchor references in schema positions in place."""
    version = spec.get("openapi")
    if not isinstance(version, str) or not version.startswith(("3.1.", "3.2.")):
        return
    anchors: dict[str, list[str]] = {}
    references: list[tuple[dict, str]] = []
    identity = False
    for node, pointer in schema_nodes(spec):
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
