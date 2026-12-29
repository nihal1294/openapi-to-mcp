"""Per-tool registry for recursive local JSON Schema references."""

from __future__ import annotations

import hashlib
from typing import Any

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.anchors import resolve_anchor
from openapi_to_mcp.schema.converter import SchemaConverter
from openapi_to_mcp.schema.dialects import (
    _children,
    _resolve_local,
    check_schema_dialects,
)
from openapi_to_mcp.schema.fidelity import check_schema_fidelity
from openapi_to_mcp.schema.reachability import reachable_nodes, same_instance_children

_MAX_NODES = 4096
_MAX_DEFINITIONS = 64


class SchemaRegistry:
    """Convert tool inputs and keep recursive definitions at the tool schema root."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec
        self.definitions: dict[str, dict[str, Any]] = {}
        self._targets: dict[int, str] = {}
        self._root: object = None
        self._converter: SchemaConverter | None = None

    def convert(self, schema: object) -> dict[str, Any]:
        """Convert one source schema, registering local references only if recursive."""
        check_schema_dialects(schema, self.spec, allow_dynamic=True)
        check_schema_fidelity(
            schema, self.spec, reject_recursive=False, allow_dynamic=True
        )
        nodes, edges, same_instance_edges = _graph(schema, self.spec)
        reachable = reachable_nodes(id(schema), edges)
        nodes = {key: value for key, value in nodes.items() if key in reachable}
        dynamic = any(
            "$dynamicRef" in node or "$dynamicAnchor" in node for node in nodes.values()
        )
        if not dynamic and not _cyclic(nodes, edges):
            converter = SchemaConverter(self.spec, raise_on_error=True)
            converter.root_schema = schema
            return converter.convert(schema)
        if not SchemaConverter(self.spec).is_modern_openapi:
            raise SchemaError(
                "Recursive or dynamic schemas require OpenAPI 3.1 or later"
            )
        if _cyclic(nodes, same_instance_edges):
            raise SchemaError(
                "Recursive schema can revisit the same instance without descending"
            )
        self._root = schema
        converter = SchemaConverter(self.spec, raise_on_error=True)
        converter.root_schema = schema
        converter.registry = self
        self._converter = converter
        try:
            return converter.convert(schema)
        finally:
            self._converter = None

    def reference(self, ref: str) -> dict[str, str]:
        """Create a local tool-root reference and register its converted target."""
        target = _target(ref, self.spec, self._root)
        if not isinstance(target, (dict, bool)):
            raise SchemaError(f"Unresolved local schema reference: {ref}")
        identity = id(target)
        key = self._targets.get(identity)
        if key is None:
            if len(self.definitions) >= _MAX_DEFINITIONS:
                raise SchemaError("Recursive schema exceeds the definition limit")
            key = "schema_" + hashlib.sha256(ref.encode("utf-8")).hexdigest()
            if key in self.definitions:
                raise SchemaError("Recursive schema definition name collision")
            self._targets[identity] = key
            self.definitions[key] = {}
            if self._converter is None:
                raise SchemaError("Recursive schema converter is not active")
            self.definitions[key] = self._converter.convert(target)
        return {"$ref": f"#/$defs/{key}"}

    def attach(self, input_schema: dict[str, Any]) -> None:
        """Add definitions without overwriting any pre-existing tool definitions."""
        if not self.definitions:
            return
        defs = input_schema.setdefault("$defs", {})
        if not isinstance(defs, dict) or defs.keys() & self.definitions.keys():
            raise SchemaError(
                "Recursive schema definitions conflict with tool definitions"
            )
        defs.update(self.definitions)


def has_schema_reference(schema: object) -> bool:
    """Find references in schema-valued positions without reading annotations."""
    pending = [schema]
    seen: set[int] = set()
    while pending:
        node = pending.pop()
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        if "$ref" in node or "$dynamicRef" in node or "$recursiveRef" in node:
            return True
        pending.extend(_children(node))
    return False


def _target(ref: str, spec: dict[str, Any], root: object) -> object:
    if ref.startswith("#/"):
        return _resolve_local(ref, spec)
    if ref.startswith("#"):
        return resolve_anchor(ref, spec, root)
    return None


def _graph(
    schema: object, spec: dict[str, Any]
) -> tuple[dict[int, dict], dict[int, set[int]], dict[int, set[int]]]:
    nodes: dict[int, dict] = {}
    edges: dict[int, set[int]] = {}
    same: dict[int, set[int]] = {}
    pending = [schema]
    while pending:
        node = pending.pop()
        if not isinstance(node, dict) or id(node) in nodes:
            continue
        if len(nodes) >= _MAX_NODES:
            raise SchemaError("Schema exceeds the recursive reference analysis limit")
        identity = id(node)
        nodes[identity] = node
        all_children = [child for child in _children(node) if isinstance(child, dict)]
        # Declarations and contentSchema are discovered but do not apply by
        # themselves. A $ref to a declaration adds an evaluation edge below.
        evaluation = {
            key: value
            for key, value in node.items()
            if key not in {"$defs", "definitions", "contentSchema"}
        }
        evaluated_children = _children(evaluation)
        same_children = same_instance_children(node)
        ref = node.get("$dynamicRef", node.get("$ref"))
        if isinstance(ref, str):
            target = _target(ref, spec, schema)
            all_children.append(target)
            evaluated_children.append(target)
            same_children.append(target)
        children = [child for child in all_children if isinstance(child, dict)]
        edges[identity] = {
            id(child) for child in evaluated_children if isinstance(child, dict)
        }
        same[identity] = {
            id(child) for child in same_children if isinstance(child, dict)
        }
        pending.extend(children)
    return nodes, edges, same


def _cyclic(nodes: dict[int, dict], edges: dict[int, set[int]]) -> bool:
    done: set[int] = set()
    active: set[int] = set()
    for start in nodes:
        if start in done:
            continue
        stack = [(start, False)]
        while stack:
            node, leaving = stack.pop()
            if leaving:
                active.remove(node)
                done.add(node)
            elif node in active:
                return True
            elif node not in done:
                active.add(node)
                stack.append((node, True))
                stack.extend((child, False) for child in edges.get(node, ()))
    return False
