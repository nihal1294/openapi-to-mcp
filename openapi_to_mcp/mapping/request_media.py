"""Plan explicit request-body representations and their input schemas."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from openapi_to_mcp.common.form_media import normalize_form_media, resolve_local
from openapi_to_mcp.common.media_charset import parse_request_media_type
from openapi_to_mcp.common.multipart import MAX_BINARY_BYTES, normalize_multipart
from openapi_to_mcp.mapping.request_media_special import (
    _binary_schema,
    _implicit_binary,
    _is_binary,
    _restore_binary_annotations,
    _sequence_variant,
)
from openapi_to_mcp.mapping.tool_examples import add_media_example
from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema

if TYPE_CHECKING:
    from openapi_to_mcp.schema.registry import SchemaRegistry


def normalize_request_media(
    spec: dict[str, Any],
    request_body: dict[str, Any],
    *,
    registry: SchemaRegistry | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]] | None:
    """Return the body input schema and serialization metadata for each media option.

    Multiple options require an explicit contentType and value. Unsupported
    alternatives fail planning rather than silently sending the wrong format.
    """
    body = resolve_local(spec, request_body)
    content = body.get("content")
    if not isinstance(content, dict):
        return None
    if not content:
        return (
            (None, {"required": True, "content_type": None})
            if body.get("required") is True
            else None
        )
    if len(content) == 1:
        only_type, only_media = next(iter(content.items()))
        if isinstance(only_media, dict):
            resolved_media = _resolve_media(spec, only_media)
            if (
                "itemSchema" not in resolved_media
                and not isinstance(resolved_media.get("schema"), (dict, bool))
                and not (
                    "schema" not in resolved_media and _implicit_binary(spec, only_type)
                )
            ):
                return (
                    (None, {"required": True, "content_type": None})
                    if body.get("required") is True
                    else None
                )
    choices: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    if not all(isinstance(name, str) for name in content):
        raise ValueError("Invalid request media entry.")
    for media_type, raw_media in sorted(content.items()):
        if not isinstance(raw_media, dict):
            raise ValueError("Invalid request media entry.")  # noqa: TRY004
        media = _resolve_media(spec, raw_media)
        choices.append((media_type, *_plan_variant(spec, media_type, media, registry)))
    required = body.get("required", False) is True
    if len(choices) == 1:
        name, schema, variant = choices[0]
        return schema, {"required": required, "content_type": name, **variant}
    variants = {name: variant for name, _, variant in choices}
    schema = {
        "oneOf": [
            {
                "type": "object",
                "properties": {"contentType": {"const": name}, "value": item},
                "required": ["contentType", "value"],
                "additionalProperties": False,
            }
            for name, item, _ in choices
        ]
    }
    return schema, {
        "required": required,
        "content_type": None,
        "selection": True,
        "variants": variants,
    }


def _plan_variant(  # noqa: C901, PLR0911
    spec: dict[str, Any],
    media_type: str,
    media: dict[str, Any],
    registry: SchemaRegistry | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    essence = media_type.partition(";")[0].strip().lower()
    if not re.fullmatch(r"[a-z0-9!#$&^_.+\-]+/[a-z0-9!#$&^_.+\-]+", essence) or any(
        char < " " or char > "~" for char in media_type
    ):
        raise ValueError(f"Unsupported request media type: {media_type}")
    if "itemSchema" in media:
        parse_request_media_type(media_type, utf8=True)
        return _sequence_variant(spec, essence, media, registry)
    source = media.get("schema")
    if "schema" not in media and _implicit_binary(spec, essence):
        source = {}
    if not isinstance(source, (dict, bool)):
        raise ValueError(f"Request media {media_type} requires a schema.")  # noqa: TRY004
    if essence == "multipart/form-data":
        return _multipart_variant(spec, media_type, media, registry)
    if essence in {"application/xml", "text/xml"} or essence.endswith("+xml"):
        parse_request_media_type(media_type, utf8=True)
        from openapi_to_mcp.common.xml_codec import normalize_xml_schema  # noqa: PLC0415

        metadata = normalize_xml_schema(spec, source)
        schema = (
            registry.convert(source)
            if registry is not None
            else openapi_schema_to_json_schema(source, spec, raise_on_error=True)
        )
        _add_example(spec, media, schema)
        return schema, {"kind": "xml", "xml": metadata}
    if (
        essence != "application/json"
        and not essence.endswith("+json")
        and essence != "application/x-www-form-urlencoded"
        and _is_binary(spec, source, essence)
    ):
        parse_request_media_type(media_type)
        return _binary_schema(), {"kind": "binary", "maxBytes": MAX_BINARY_BYTES}
    if essence in {
        "application/json",
        "application/x-www-form-urlencoded",
        "text/plain",
    } or essence.endswith("+json"):
        parse_request_media_type(media_type, utf8=True)
    form = (
        normalize_form_media(spec, media)
        if essence == "application/x-www-form-urlencoded"
        else None
    )
    schema = (
        registry.convert(source)
        if registry is not None
        else openapi_schema_to_json_schema(source, spec, raise_on_error=True)
    )
    _add_example(spec, media, schema)
    if form is not None:
        return schema, {"form": form}
    if essence == "application/json" or essence.endswith("+json"):
        return schema, {}
    if essence == "text/plain":
        resolved = resolve_local(spec, source)
        if resolved.get("type") != "string":
            raise ValueError("Text request bodies require a string schema.")
        return schema, {}
    raise ValueError(f"Unsupported request media type: {media_type}")


def _resolve_media(spec: dict[str, Any], media: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in media and {"schema", "itemSchema"}.intersection(media):
        raise ValueError("Request media reference cannot override its schema.")
    return resolve_local(spec, media)


def _multipart_variant(
    spec: dict[str, Any],
    media_type: str,
    media: dict[str, Any],
    registry: SchemaRegistry | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if ";" in media_type:
        raise ValueError("Multipart request media parameters are unsupported.")
    schema, metadata = normalize_multipart(spec, media)
    _restore_binary_annotations(spec, media, schema, metadata)
    schema = (
        registry.convert(schema)
        if registry is not None
        else openapi_schema_to_json_schema(schema, spec, raise_on_error=True)
    )
    return schema, {"kind": "multipart", "multipart": metadata}


def _add_example(
    spec: dict[str, Any], media: dict[str, Any], schema: dict[str, Any]
) -> None:
    def resolve(ref: str) -> dict[str, Any]:
        try:
            return resolve_local(spec, {"$ref": ref})
        except ValueError:
            return {}

    add_media_example(media, schema, resolve)
