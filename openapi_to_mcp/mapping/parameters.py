"""Validate parameter combinations supported by the generated runtime."""

from typing import Any

from openapi_to_mcp.common.exceptions import MappingError

_STYLES = {
    "path": {"simple", "label", "matrix"},
    "query": {"form", "spaceDelimited", "pipeDelimited", "deepObject"},
    "header": {"simple"},
    "cookie": {"form", "cookie"},
}
_DEFAULT = {"path": "simple", "query": "form", "header": "simple", "cookie": "form"}


def validate_parameter(  # noqa: C901, PLR0912
    parameter: dict[str, Any], *, openapi_version: str | None = None
) -> None:
    """Reject combinations whose serialization cannot be represented faithfully."""
    location = parameter.get("in")
    if location == "querystring":
        return
    if location not in _STYLES:
        raise MappingError("Unsupported parameter location")
    if "content" in parameter:
        content = parameter["content"]
        if (
            not isinstance(content, dict)
            or len(content) != 1
            or next(iter(content), "") not in {"application/json", "text/plain"}
            or any(
                key in parameter
                for key in ("schema", "style", "explode", "allowReserved")
            )
        ):
            raise MappingError("Unsupported content-based parameter")
        return
    style = parameter.get("style", _DEFAULT[location])
    if not isinstance(style, str) or style not in _STYLES[location]:
        raise MappingError("Unsupported parameter style for location")
    explode = parameter.get("explode", style in ("form", "cookie"))
    if not isinstance(explode, bool):
        raise MappingError("Parameter explode must be boolean")
    schema = parameter.get("schema", {})
    schema_type = schema.get("type") if isinstance(schema, dict) else None
    modern_deep = openapi_version is not None and _at_least_32(openapi_version)
    legacy_deep = not modern_deep and "explode" not in parameter
    if style == "deepObject" and (
        (not explode and not modern_deep and not legacy_deep)
        or schema_type
        not in (("object", "array", None) if legacy_deep else ("object", None))
    ):
        raise MappingError("deepObject requires an exploded object")
    if (
        style == "deepObject"
        and schema_type == "array"
        and parameter.get("allowReserved") is True
    ):
        raise MappingError("Reserved expansion for deepObject arrays is not supported")
    if style in ("spaceDelimited", "pipeDelimited") and (
        explode or schema_type not in ("array", None)
    ):
        raise MappingError("Delimited query style requires a non-exploded array")
    if isinstance(schema, dict) and _has_nested_shape(schema):
        raise MappingError("Nested parameter values require a content media type")
    if (
        style == "cookie"
        and openapi_version is not None
        and not _at_least_32(openapi_version)
    ):
        raise MappingError("Cookie style requires OpenAPI 3.2 or later")
    if location == "cookie" and style == "form" and schema_type in ("array", "object"):
        raise MappingError("Compound form-style cookies are not supported")
    if (
        location == "cookie"
        and style == "form"
        and parameter.get("allowReserved") is True
    ):
        raise MappingError("Reserved expansion in form-style cookies is not supported")
    if style == "cookie" and not explode:
        raise MappingError("Cookie style requires explode")


def _has_nested_shape(schema: dict[str, Any]) -> bool:
    """Detect explicit nested arrays or objects in a schema parameter."""
    children: list[Any] = [
        schema[key] for key in ("items", "additionalProperties") if key in schema
    ]
    properties = schema.get("properties")
    if isinstance(properties, dict):
        children.extend(properties.values())
    for child in children:
        if not isinstance(child, dict):
            continue
        child_type = child.get("type")
        if (
            child_type in ("array", "object")
            or (
                isinstance(child_type, list)
                and any(item in ("array", "object") for item in child_type)
            )
            or any(key in child for key in ("properties", "items"))
        ):
            return True
        if any(
            isinstance(branch, dict) and _has_nested_value(branch)
            for key in ("allOf", "anyOf", "oneOf")
            for branch in (child.get(key) if isinstance(child.get(key), list) else [])
        ):
            return True
    return False


def _has_nested_value(schema: dict[str, Any]) -> bool:
    value_type = schema.get("type")
    return value_type in ("array", "object") or any(
        key in schema for key in ("items", "properties")
    )


def _at_least_32(version: str) -> bool:
    try:
        parts = version.split(".")
        return (int(parts[0]), int(parts[1])) >= (3, 2)
    except ValueError, IndexError:
        return False


def uses_bracket_form_profile(parameters: list[dict[str, Any]]) -> bool:
    """Identify the legacy deep-object array convention from parameter declarations."""
    return any(
        param.get("in") == "query"
        and param.get("style") == "deepObject"
        and param.get("explode") is None
        and param.get("_schema_type") == "array"
        for param in parameters
    )


def apply_bracket_form_profile(parameters: list[dict[str, Any]]) -> None:
    """Apply the bracket convention only to compatible query parameters."""
    if uses_bracket_form_profile(parameters):
        for param in parameters:
            if (
                param.get("style") == "deepObject"
                and param.get("_schema_type") == "array"
                and param.get("allow_reserved") is True
            ):
                raise MappingError(
                    "Reserved expansion for deepObject arrays is not supported"
                )
        for param in parameters:
            if (
                param.get("in") == "query"
                and param.get("style") in (None, "form", "deepObject")
                and param.get("allow_reserved") is not True
                and not param.get("content_type")
            ):
                param["serialization_profile"] = "bracket-form"
    for param in parameters:
        param.pop("_schema_type", None)
