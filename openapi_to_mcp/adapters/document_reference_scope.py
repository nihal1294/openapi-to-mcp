"""Check schema resource scope on the path to a selected fragment."""

from __future__ import annotations

from openapi_to_mcp.adapters.document_reference_context import (
    is_openapi_document,
    named_children,
)
from openapi_to_mcp.adapters.document_reference_dialects import document_default
from openapi_to_mcp.adapters.document_reference_io import MAX_POINTER_DEPTH
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.schema.dialects import _ARRAY, _MAP, _SINGLE

_SCOPE_KEYS = {"$id", "$dynamicAnchor", "$recursiveAnchor"}


def check_fragment_scope(
    document: object, fragment: str, role: str, source_spec: dict
) -> object:
    """Check ancestor resources and return the selected schema's inherited dialect."""
    inherited = document_default(document, source_spec)
    if role != "schema" or not fragment:
        return inherited
    tokens = fragment[1:].split("/")
    if len(tokens) > MAX_POINTER_DEPTH:
        raise SpecLoaderError("Reference pointer exceeds the depth limit.")
    current_role = "object" if is_openapi_document(document) else "schema"
    current = document
    for encoded in tokens:
        if current_role == "schema" and isinstance(current, dict):
            unsafe = _SCOPE_KEYS.intersection(current)
            if "$schema" in current:
                inherited = current["$schema"]
            if unsafe:
                raise SpecLoaderError(
                    f"Unsupported ancestor {min(unsafe)}: cannot preserve schema resource scope."
                )
        key = encoded.replace("~1", "/").replace("~0", "~")
        current_role = _child_role(current, current_role, key)
        if isinstance(current, dict):
            current = current.get(key)
        elif isinstance(current, list) and key.isascii() and key.isdigit():
            index = int(key)
            current = current[index] if index < len(current) else None
        else:
            return inherited
    return inherited


def _child_role(node: object, role: str, key: str) -> str:  # noqa: PLR0911
    if role == "schema":
        if key in _SINGLE:
            return "schema"
        if key in _MAP:
            return "schema_map"
        if key in _ARRAY:
            return "schema_array"
        return "data"
    if role in {"schema_map", "schema_array"}:
        return "schema"
    if role == "data":
        return role
    if isinstance(node, list):
        return "object" if role == "map" else role
    if isinstance(node, dict):
        return next(
            (
                child_role
                for name, _, child_role in named_children(node, role)
                if name == key
            ),
            "data",
        )
    return "data"
