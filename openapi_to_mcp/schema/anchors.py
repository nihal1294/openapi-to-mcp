"""Resolve local schema anchors without retrieving external resources."""

import re
from typing import Any
from urllib.parse import unquote

from openapi_to_mcp.common.exceptions import SchemaError


def _document_schemas(spec: dict[str, Any]) -> list[object]:
    roots: list[object] = []
    components = spec.get("components", {})
    schemas = components.get("schemas", {}) if isinstance(components, dict) else {}
    if isinstance(schemas, dict):
        roots.extend(schemas.values())
    pending: list[object] = [spec]
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, dict):
            for key, child in value.items():
                if key == "schema":
                    roots.append(child)
                elif key not in {
                    "example",
                    "examples",
                    "value",
                    "default",
                    "enum",
                    "const",
                    "schemas",
                } and not key.startswith("x-"):
                    pending.append(child)
    return roots


def resolve_anchor(ref: str, spec: dict[str, Any], root: object) -> object:
    """Find a unique static anchor in schema positions of the OpenAPI document."""
    from openapi_to_mcp.schema.dialects import _children  # noqa: PLC0415

    roots = [root, *_document_schemas(spec)]
    seen: set[int] = set()
    matches: list[object] = []
    while roots:
        node = roots.pop()
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        if "$id" in node:
            raise SchemaError(
                "Local anchors cannot be resolved safely with schema $id resources"
            )
        name = unquote(ref[1:])
        if node.get("$anchor") == name or node.get("$dynamicAnchor") == name:
            if node.get("$anchor") == node.get("$dynamicAnchor"):
                raise SchemaError(f"Ambiguous local schema anchor: {ref}")
            matches.append(node)
        roots.extend(_children(node))
    if len(matches) > 1:
        raise SchemaError(f"Ambiguous local schema anchor: {ref}")
    return matches[0] if matches else None


def resolve_dynamic_anchor(
    ref: object, spec: dict[str, Any], root: object
) -> dict[str, Any]:
    """Resolve only an unambiguous named dynamic anchor in one resource."""
    if not isinstance(ref, str) or not ref.startswith("#"):
        raise SchemaError("$dynamicRef must target a local named dynamic anchor")
    name = unquote(ref[1:])
    if not re.fullmatch(r"[A-Za-z_][-A-Za-z0-9._]*", name, re.ASCII):
        raise SchemaError("$dynamicRef must target a local named dynamic anchor")
    target = resolve_anchor(ref, spec, root)
    if not isinstance(target, dict) or target.get("$dynamicAnchor") != name:
        raise SchemaError(f"Unresolved local dynamic anchor: {ref}")
    return target
