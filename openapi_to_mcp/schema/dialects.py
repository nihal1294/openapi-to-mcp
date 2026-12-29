"""Check dialect declarations in schema positions without fetching references."""

from typing import Any
from urllib.parse import unquote

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.anchors import resolve_anchor, resolve_dynamic_anchor

OAS_DIALECT_ALIASES = {
    "https://spec.openapis.org/oas/3.1/dialect/2024-11-10": "https://spec.openapis.org/oas/3.1/dialect/base",
    "https://spec.openapis.org/oas/3.2/dialect/2026-02-26": "https://spec.openapis.org/oas/3.2/dialect/2025-09-17",
}
SUPPORTED_DIALECTS = frozenset(
    {
        "https://json-schema.org/draft/2020-12/schema",
        *OAS_DIALECT_ALIASES,
        *OAS_DIALECT_ALIASES.values(),
    }
)
_SINGLE = frozenset(
    {
        "additionalProperties",
        "unevaluatedProperties",
        "propertyNames",
        "items",
        "contains",
        "unevaluatedItems",
        "not",
        "if",
        "then",
        "else",
        "contentSchema",
        "additionalItems",
    }
)
_ARRAY = frozenset({"allOf", "anyOf", "oneOf", "prefixItems"})
_MAP = frozenset(
    {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}
)


def check_schema_dialects(
    schema: object, spec: dict[str, Any], *, allow_dynamic: bool = False
) -> None:
    """Reject explicit unsupported dialects in schemas and local references.

    Only schema-valued keywords are traversed; annotation values are data.
    """
    if "jsonSchemaDialect" in spec and not (
        isinstance(schema, dict) and "$schema" in schema
    ):
        _check(spec["jsonSchemaDialect"], "jsonSchemaDialect")
    seen: set[int] = set()
    pending = [schema]
    while pending:
        node = pending.pop()
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        if "$schema" in node:
            _check(node["$schema"], "$schema")
        pending.extend(_children(node))
        if allow_dynamic and "$dynamicRef" in node:
            pending.append(resolve_dynamic_anchor(node["$dynamicRef"], spec, schema))
        ref = node.get("$ref")
        if isinstance(ref, str):
            if ref.startswith("#/"):
                target = _resolve_local(ref, spec)
            elif ref.startswith("#") and len(ref) > 1:
                target = resolve_anchor(ref, spec, schema)
            else:
                raise SchemaError(
                    "Only local schema references are supported. Bundle external references before generation."
                )
            if not isinstance(target, (bool, dict)):
                raise SchemaError(f"Unresolved local schema reference: {ref}")
            pending.append(target)


def _children(node: dict[str, Any]) -> list[object]:
    result = [node.get(key) for key in _SINGLE]
    for key in _ARRAY:
        value = node.get(key)
        if isinstance(value, list):
            result.extend(value)
    for key in _MAP:
        value = node.get(key)
        if isinstance(value, dict):
            result.extend(value.values())
    return result


def _resolve_local(ref: str, spec: dict[str, Any]) -> object:
    target: object = spec
    for raw_part in unquote(ref[2:]).split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(target, dict):
                target = target[part]
            elif (
                isinstance(target, list)
                and part.isascii()
                and part.isdigit()
                and (part == "0" or not part.startswith("0"))
            ):
                target = target[int(part)]
            else:
                return None
        except KeyError, IndexError, ValueError:
            return None
    return target


def _check(dialect: object, keyword: str) -> None:
    if not isinstance(dialect, str) or dialect not in SUPPORTED_DIALECTS:
        raise SchemaError(f"Unsupported {keyword} dialect: {dialect!r}")
