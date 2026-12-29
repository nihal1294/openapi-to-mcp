"""Plan raw binary and finite sequential request representations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from openapi_to_mcp.common.form_media import resolve_local
from openapi_to_mcp.common.multipart import MAX_BINARY_BYTES
from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema

if TYPE_CHECKING:
    from openapi_to_mcp.schema.registry import SchemaRegistry


def _implicit_binary(spec: dict[str, Any], media_type: object) -> bool:
    if not isinstance(media_type, str):
        return False
    essence = media_type.partition(";")[0].strip().lower()
    return str(spec.get("openapi", "")).startswith(("3.1.", "3.2.")) and (
        essence == "application/octet-stream"
        or essence.split("/", 1)[0] in {"image", "audio", "video", "font"}
    )


_SEQUENCE_TYPES = {"application/x-ndjson", "application/ndjson", "application/json-seq"}
_SEQUENCE_MAX_ITEMS = 1024


def _sequence_variant(
    spec: dict[str, Any],
    essence: str,
    media: dict[str, Any],
    registry: SchemaRegistry | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if (
        not str(spec.get("openapi", "")).startswith("3.2.")
        or essence not in _SEQUENCE_TYPES
    ):
        raise ValueError("Unsupported sequential request media type.")
    if "schema" in media:
        raise ValueError(
            "Sequential request media cannot combine schema and itemSchema."
        )
    if any(key in media for key in ("encoding", "prefixEncoding", "itemEncoding")):
        raise ValueError("Sequential request encodings are unsupported.")
    item = media["itemSchema"]
    if not isinstance(item, (dict, bool)):
        raise ValueError("Sequential request itemSchema must be a schema.")  # noqa: TRY004
    converted = (
        registry.convert(item)
        if registry is not None
        else openapi_schema_to_json_schema(item, spec, raise_on_error=True)
    )
    schema = {"type": "array", "items": converted, "maxItems": _SEQUENCE_MAX_ITEMS}
    return schema, {
        "kind": "sequence",
        "sequenceFormat": "json-seq" if essence == "application/json-seq" else "ndjson",
    }


def _is_binary(spec: dict[str, Any], schema: object, essence: str) -> bool:
    if not isinstance(schema, dict):
        return False
    if "$ref" in schema and set(schema) - {"$ref", "description", "summary"}:
        return False
    resolved = resolve_local(spec, schema)
    allowed = {
        "type",
        "format",
        "contentMediaType",
        "title",
        "description",
        "deprecated",
        "example",
        "examples",
    }
    if any(key not in allowed and not key.startswith("x-") for key in resolved):
        return False
    version = str(spec.get("openapi", ""))
    if version.startswith("3.0."):
        return resolved.get("type") == "string" and resolved.get("format") == "binary"
    known_binary = essence == "application/octet-stream" or essence.split("/", 1)[
        0
    ] in {"image", "audio", "video", "font"}
    return known_binary and "type" not in resolved and "format" not in resolved


def _binary_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "base64": {
                "type": "string",
                "maxLength": ((MAX_BINARY_BYTES + 2) // 3) * 4,
                "pattern": "^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$",
            }
        },
        "required": ["base64"],
        "additionalProperties": False,
    }


def _restore_binary_annotations(
    spec: dict[str, Any],
    media: dict[str, Any],
    schema: dict[str, Any],
    metadata: dict[str, Any],
) -> None:
    """Keep annotations used by directional conversion on projected binary fields."""
    original = resolve_local(spec, media.get("schema"))
    properties = original.get("properties", {})
    for name, field in metadata["fields"].items():
        if field.get("kind") != "binary":
            continue
        source = resolve_local(spec, properties[name])
        projected = schema["properties"][name]
        for key in ("title", "description", "deprecated", "readOnly", "writeOnly"):
            if key in source:
                projected[key] = source[key]
