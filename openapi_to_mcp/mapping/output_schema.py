"""Helpers for extracting MCP tool output schemas from OpenAPI responses."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.common.form_media import resolve_local
from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)
_HTTP_STATUS_CODE_LENGTH = 3
_OUTPUT_DIALECTS_32 = frozenset(
    {
        "https://json-schema.org/draft/2020-12/schema",
        "https://spec.openapis.org/oas/3.2/dialect/2025-09-17",
        "https://spec.openapis.org/oas/3.2/dialect/2026-02-26",
    }
)

# Only keywords whose conversion is understood here can contribute to an
# advertised output promise. Annotations are not traversed as schemas.
_ANNOTATIONS = frozenset(
    {
        "title",
        "description",
        "default",
        "examples",
        "example",
        "readOnly",
        "writeOnly",
        "deprecated",
        "externalDocs",
    }
)
_COMMON_KEYWORDS = frozenset(
    {"type", "enum", "const", "nullable", "$ref", "allOf", "anyOf"}
)
_OBJECT_KEYWORDS = frozenset(
    {
        "properties",
        "required",
        "additionalProperties",
        "minProperties",
        "maxProperties",
        "patternProperties",
        "propertyNames",
        "dependentRequired",
        "dependentSchemas",
    }
)
_ARRAY_KEYWORDS = frozenset(
    {"items", "prefixItems", "minItems", "maxItems", "uniqueItems"}
)
_STRING_KEYWORDS = frozenset({"minLength", "maxLength", "pattern"})
_NUMBER_KEYWORDS = frozenset(
    {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"}
)
_SUPPORTED_KEYWORDS = (
    _ANNOTATIONS
    | _COMMON_KEYWORDS
    | _OBJECT_KEYWORDS
    | _ARRAY_KEYWORDS
    | _STRING_KEYWORDS
    | _NUMBER_KEYWORDS
    | {"format"}
)
_KNOWN_STRING_FORMATS = frozenset(
    {
        "date",
        "date-time",
        "time",
        "duration",
        "email",
        "idn-email",
        "hostname",
        "idn-hostname",
        "ipv4",
        "ipv6",
        "uri",
        "uri-reference",
        "iri",
        "iri-reference",
        "uuid",
        "json-pointer",
        "relative-json-pointer",
        "regex",
        "byte",
        "binary",
        "password",
    }
)


def extract_output_schema(  # noqa: C901, PLR0911, PLR0912
    operation: dict[str, Any],
    spec: dict[str, Any],
    resolve_ref: Callable[[str], dict[str, Any]],
) -> dict[str, Any] | None:
    """Describe every documented success, or omit an unsafe output promise."""
    if not _supported_document(spec):
        return None
    responses = operation.get("responses")
    if not isinstance(responses, dict):
        return None
    codes = sorted(
        code for code in responses if isinstance(code, str) and _may_be_success(code)
    )
    if not codes:
        return None
    schemas: list[dict[str, Any]] = []
    for code in codes:
        if code.lower() in {"204", "205", "2xx", "default"}:
            return None
        response = responses[code]
        if isinstance(response, dict) and isinstance(response.get("$ref"), str):
            if not response["$ref"].startswith("#/"):
                return None
            response = resolve_ref(response["$ref"])
        if not isinstance(response, dict):
            return None
        raw_schemas = _response_schemas(response, operation, spec)
        if not raw_schemas:
            return None
        for schema in raw_schemas:
            if (
                _possibly_nullable(schema, resolve_ref, set())
                or not _raw_object_guarantee(schema, resolve_ref, set())
                or _has_unsafe_conversion(
                    schema,
                    resolve_ref,
                    set(),
                    directional=str(spec.get("openapi", "")).startswith("3.0."),
                    modern=str(spec.get("openapi", "")).startswith(("3.1.", "3.2.")),
                )
            ):
                return None
            try:
                converted = openapi_schema_to_json_schema(
                    schema, spec, raise_on_error=True, direction="response"
                )
            except SchemaError:
                logger.warning(
                    "Skipping outputSchema because response schema conversion failed."
                )
                return None
            if _has_resolution_error(converted) or not _supports_structured_output(
                converted
            ):
                return None
            if "type" not in converted:
                converted = {"type": "object", **converted}
            if converted not in schemas:
                schemas.append(converted)
    if len(schemas) == 1:
        return schemas[0]
    return {"type": "object", "anyOf": schemas}


def _supported_document(spec: dict[str, Any]) -> bool:
    version = spec.get("openapi")
    if "swagger" in spec and spec["swagger"] != "2.0":
        return False
    if "openapi" in spec and (
        not isinstance(version, str) or not version.startswith(("3.0.", "3.1.", "3.2."))
    ):
        return False
    if "jsonSchemaDialect" not in spec:
        return True
    dialect = spec["jsonSchemaDialect"]
    return (
        isinstance(version, str)
        and version.startswith("3.2.")
        and isinstance(dialect, str)
        and dialect in _OUTPUT_DIALECTS_32
    )


def _may_be_success(code: str) -> bool:
    return code.lower() in {"2xx", "default"} or (
        len(code) == _HTTP_STATUS_CODE_LENGTH
        and code.isascii()
        and code.isdigit()
        and code.startswith("2")
    )


def _is_json(media_type: object) -> bool:
    if not isinstance(media_type, str):
        return False
    essence = media_type.partition(";")[0].strip().lower()
    main_type, _, subtype = essence.partition("/")
    return main_type == "application" and (
        subtype == "json" or (subtype.endswith("+json") and "*" not in subtype)
    )


def _response_schemas(  # noqa: PLR0911
    response: dict[str, Any], operation: dict[str, Any], spec: dict[str, Any]
) -> list[dict[str, Any]] | None:
    if "content" in response:
        content = response["content"]
        if not isinstance(content, dict) or not content:
            return None
        schemas = []
        if not all(isinstance(key, str) for key in content):
            return None
        for media_type in sorted(content):
            media = content[media_type]
            if not _is_json(media_type) or not isinstance(media, dict):
                return None
            schema = _media_schema(media, spec)
            if not isinstance(schema, dict) or not schema:
                return None
            schemas.append(schema)
        return schemas
    produces = operation.get("produces", spec.get("produces"))
    if produces is not None and (
        not isinstance(produces, list)
        or not produces
        or not all(map(_is_json, produces))
    ):
        return None
    schema = response.get("schema")
    return [schema] if isinstance(schema, dict) and schema else None


def _media_schema(media: dict[str, Any], spec: dict[str, Any]) -> object:
    if not str(spec.get("openapi", "")).startswith("3.2."):
        return media.get("schema")
    if "$ref" in media and ("itemSchema" in media or "schema" in media):
        return None
    try:
        media = resolve_local(spec, media)
    except ValueError:
        return None
    if "itemSchema" in media:
        return None
    schema = media.get("schema")
    if isinstance(schema, dict) and "$schema" in schema:
        dialect = schema["$schema"]
        if not isinstance(dialect, str) or dialect not in _OUTPUT_DIALECTS_32:
            return None
        schema = {key: value for key, value in schema.items() if key != "$schema"}
    return schema


def _possibly_nullable(
    schema: dict[str, Any],
    resolve_ref: Callable[[str], dict[str, Any]],
    active_refs: set[str],
) -> bool:
    # Nullable composition can be lost during conversion when no type is stated.
    if schema.get("nullable") is True:
        return True
    ref = schema.get("$ref")
    if isinstance(ref, str):
        if ref in active_refs:
            return True
        resolved = resolve_ref(ref)
        if not isinstance(resolved, dict) or not resolved:
            return True
        if _possibly_nullable(resolved, resolve_ref, active_refs | {ref}):
            return True
    for key in ("allOf", "anyOf", "oneOf"):
        branches = schema.get(key)
        if isinstance(branches, list) and any(
            isinstance(branch, dict)
            and _possibly_nullable(branch, resolve_ref, active_refs)
            for branch in branches
        ):
            return True
    return False


def _raw_object_guarantee(
    schema: dict[str, Any],
    resolve_ref: Callable[[str], dict[str, Any]],
    active_refs: set[str],
) -> bool:
    """Prove object shape from source constraints rather than inferred types."""
    schema_type = schema.get("type")
    if schema_type is not None:
        return schema_type in ("object", ["object"])
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref not in active_refs:
        resolved = resolve_ref(ref)
        if isinstance(resolved, dict) and _raw_object_guarantee(
            resolved, resolve_ref, active_refs | {ref}
        ):
            return True
    for key in ("anyOf", "oneOf"):
        branches = schema.get(key)
        if (
            isinstance(branches, list)
            and branches
            and all(
                isinstance(item, dict)
                and _raw_object_guarantee(item, resolve_ref, active_refs)
                for item in branches
            )
        ):
            return True
    branches = schema.get("allOf")
    return isinstance(branches, list) and any(
        isinstance(item, dict) and _raw_object_guarantee(item, resolve_ref, active_refs)
        for item in branches
    )


def _has_unsafe_conversion(  # noqa: C901, PLR0911, PLR0912
    schema: dict[str, Any],
    resolve_ref: Callable[[str], dict[str, Any]],
    active_refs: set[str],
    *,
    directional: bool,
    modern: bool,
) -> bool:
    """Reject source schema semantics the converter cannot faithfully preserve."""
    if any(
        key not in _SUPPORTED_KEYWORDS and not key.startswith("x-") for key in schema
    ):
        return True
    if schema.get("writeOnly") is True and not (directional or modern):
        return True
    if "prefixItems" in schema and (
        not modern
        or not isinstance(schema["prefixItems"], list)
        or not schema["prefixItems"]
    ):
        return True
    if not _valid_object_constraints(schema):
        return True
    schema_type = schema.get("type")
    types = [schema_type] if isinstance(schema_type, str) else schema_type
    if types is not None and (
        not isinstance(types, list)
        or not types
        or not all(
            isinstance(t, str)
            and t
            in {"object", "array", "string", "integer", "number", "boolean", "null"}
            for t in types
        )
    ):
        return True
    types = types or []
    if schema.get("nullable") is True and not types:
        return True
    untyped = modern and not types
    if (
        not untyped
        and any(key in schema for key in _OBJECT_KEYWORDS)
        and "object" not in types
    ):
        return True
    if any(key in schema for key in _ARRAY_KEYWORDS) and "array" not in types:
        return True
    if (
        not untyped
        and any(key in schema for key in _STRING_KEYWORDS)
        and "string" not in types
    ):
        return True
    if (
        not untyped
        and any(key in schema for key in _NUMBER_KEYWORDS)
        and not {
            "integer",
            "number",
        }.intersection(types)
    ):
        return True
    if "format" in schema:
        fmt = schema["format"]
        if "string" in types and (
            not isinstance(fmt, str) or fmt not in _KNOWN_STRING_FORMATS
        ):
            return True
        if not {"string", "number", "integer"}.intersection(types):
            return True
    ref = schema.get("$ref")
    if ref is not None:
        if not isinstance(ref, str) or not ref.startswith("#/") or ref in active_refs:
            return True
        # The converter merges siblings after dereferencing; avoid altered semantics.
        if any(
            key not in _ANNOTATIONS and key != "$ref" and not key.startswith("x-")
            for key in schema
        ):
            return True
        resolved = resolve_ref(ref)
        if not isinstance(resolved, dict) or _has_unsafe_conversion(
            resolved,
            resolve_ref,
            active_refs | {ref},
            directional=directional,
            modern=modern,
        ):
            return True
    children = _property_schemas(schema)
    # Across composition branches a required list and its directional property
    # may be declared separately. Avoid promising that such a rewrite is safe.
    for key in ("allOf", "anyOf"):
        if key in schema:
            branches = schema[key]
            if not isinstance(branches, list) or not branches:
                return True
            directional = False
            children.extend(branches)
    return any(
        not isinstance(child, (dict, bool))
        or (
            isinstance(child, dict)
            and _has_unsafe_conversion(
                child, resolve_ref, active_refs, directional=directional, modern=modern
            )
        )
        for child in children
    )


def _valid_object_constraints(schema: dict[str, Any]) -> bool:
    for key in ("minProperties", "maxProperties"):
        if key in schema and (type(schema[key]) is not int or schema[key] < 0):
            return False
    for key in (
        "properties",
        "patternProperties",
        "dependentSchemas",
        "dependentRequired",
    ):
        if key in schema and not isinstance(schema[key], dict):
            return False
    for pattern in schema.get("patternProperties", {}):
        try:
            re.compile(pattern)
        except re.error, OverflowError, TypeError:
            return False
    return all(
        isinstance(names, list)
        and all(isinstance(name, str) for name in names)
        and len(set(names)) == len(names)
        for names in schema.get("dependentRequired", {}).values()
    )


def _property_schemas(schema: dict[str, Any]) -> list[object]:
    children: list[object] = []
    for key in ("properties", "patternProperties", "dependentSchemas"):
        children.extend(schema.get(key, {}).values())
    children.extend(
        schema[key]
        for key in ("items", "additionalProperties", "propertyNames")
        if key in schema
    )
    if isinstance(schema.get("prefixItems"), list):
        children.extend(schema["prefixItems"])
    return children


def _has_resolution_error(schema: dict[str, Any]) -> bool:
    description = schema.get("description")
    if isinstance(description, str) and description.startswith(
        (
            "Unresolved reference:",
            "Resolved reference is not an object:",
            "Cyclic reference detected:",
        )
    ):
        return True
    children = _property_schemas(schema)
    children.append(schema.get("not"))
    for key in ("allOf", "anyOf", "oneOf"):
        branches = schema.get(key)
        if isinstance(branches, list):
            children.extend(branches)
    return any(
        isinstance(child, dict) and _has_resolution_error(child) for child in children
    )


def _supports_structured_output(schema: dict[str, Any]) -> bool:
    """Return whether every value admitted by the schema is an object."""
    schema_type = schema.get("type")
    if schema_type is not None:
        return schema_type in ("object", ["object"])
    if "properties" in schema:
        # The converter infers an object type for properties.
        return False
    for key in ("anyOf", "oneOf"):
        branches = schema.get(key)
        if (
            isinstance(branches, list)
            and branches
            and all(
                isinstance(item, dict) and _supports_structured_output(item)
                for item in branches
            )
        ):
            return True
    branches = schema.get("allOf")
    return isinstance(branches, list) and any(
        isinstance(item, dict) and _supports_structured_output(item)
        for item in branches
    )
