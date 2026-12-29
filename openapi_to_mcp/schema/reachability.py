"""Find schema nodes reachable through evaluation edges."""

from typing import Any


def reachable_nodes(start: int, edges: dict[int, set[int]]) -> set[int]:
    """Follow applicator and reference edges from a schema root."""
    seen: set[int] = set()
    pending = [start]
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        pending.extend(edges.get(node, ()))
    return seen


_PROGRESS_SINGLE = {
    "items",
    "contains",
    "unevaluatedItems",
    "additionalItems",
    "additionalProperties",
    "unevaluatedProperties",
    "propertyNames",
}
_PROGRESS_MAP = {"properties", "patternProperties"}
_PROGRESS_ARRAY = {"prefixItems"}


def same_instance_children(node: dict[str, Any]) -> list[object]:
    children: list[object] = []
    for key, value in node.items():
        if key in _PROGRESS_SINGLE or key in _PROGRESS_MAP or key in _PROGRESS_ARRAY:
            continue
        if key in {"not", "if", "then", "else"}:
            children.append(value)
        elif key in {"allOf", "anyOf", "oneOf"} and isinstance(value, list):
            children.extend(value)
        elif key == "dependentSchemas" and isinstance(value, dict):
            children.extend(value.values())
    return children
