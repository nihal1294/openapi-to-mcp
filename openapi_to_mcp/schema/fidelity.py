"""Reject constructs that cannot be represented faithfully by inlining."""

from typing import Any

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.anchors import resolve_anchor, resolve_dynamic_anchor
from openapi_to_mcp.schema.dialects import (
    _ARRAY,
    _MAP,
    _SINGLE,
    _children,
    _resolve_local,
)

_UNSUPPORTED = frozenset(
    {
        "$id",
        "$dynamicAnchor",
        "$dynamicRef",
        "$recursiveAnchor",
        "$recursiveRef",
        "$vocabulary",
        "dependencies",
    }
)


def check_schema_fidelity(  # noqa: C901
    schema: object,
    spec: dict[str, Any],
    *,
    reject_recursive: bool = True,
    allow_dynamic: bool = False,
) -> None:
    """Validate schema positions and detect recursive references before conversion."""
    active: set[int] = set()
    complete: set[int] = set()
    stack: list[tuple[object, bool]] = [(schema, False)]
    while stack:
        node, leaving = stack.pop()
        if not isinstance(node, dict):
            continue
        identity = id(node)
        if leaving:
            active.remove(identity)
            complete.add(identity)
            continue
        if identity in active:
            if reject_recursive:
                raise SchemaError(
                    "Recursive schema references cannot be represented safely"
                )
            continue
        if identity in complete:
            continue
        _check_node(node, allow_dynamic=allow_dynamic)
        if allow_dynamic and "$dynamicAnchor" in node:
            name = node["$dynamicAnchor"]
            if not isinstance(name, str):
                raise SchemaError("Invalid $dynamicAnchor")
            resolve_dynamic_anchor("#" + name, spec, schema)
        active.add(identity)
        stack.append((node, True))
        stack.extend((child, False) for child in _children(node))
        if allow_dynamic and "$dynamicRef" in node:
            stack.append(
                (resolve_dynamic_anchor(node["$dynamicRef"], spec, schema), False)
            )
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/"):
            stack.append((_resolve_local(ref, spec), False))
        elif isinstance(ref, str) and ref.startswith("#"):
            stack.append((resolve_anchor(ref, spec, schema), False))


def _check_node(node: dict[str, Any], *, allow_dynamic: bool) -> None:  # noqa: C901
    unsupported = _UNSUPPORTED.intersection(node)
    if allow_dynamic:
        unsupported -= {"$dynamicAnchor", "$dynamicRef"}
        if "$dynamicRef" in node and "$ref" in node:
            raise SchemaError("$dynamicRef and $ref siblings are unsupported")
    if unsupported:
        keyword = min(unsupported)
        raise SchemaError(
            f"Unsupported schema keyword {keyword}: cannot preserve its semantics"
        )
    for key in _SINGLE:
        if key in node and not isinstance(node[key], (bool, dict)):
            raise SchemaError(f"Invalid schema-valued keyword {key}")
    for key in _ARRAY:
        if key not in node:
            continue
        value = node[key]
        if (
            not isinstance(value, list)
            or not value
            or any(not isinstance(child, (bool, dict)) for child in value)
        ):
            raise SchemaError(f"Invalid schema array {key}")
    for key in _MAP:
        if key not in node:
            continue
        value = node[key]
        if not isinstance(value, dict) or any(
            not isinstance(child, (bool, dict)) for child in value.values()
        ):
            raise SchemaError(f"Invalid schema map {key}")
