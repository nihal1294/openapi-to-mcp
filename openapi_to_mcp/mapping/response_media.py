"""Describe explicitly documented response representations for runtime codecs."""

from __future__ import annotations

from typing import Any

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.common.form_media import resolve_local
from openapi_to_mcp.common.xml_codec import XmlCodecError, normalize_xml_schema
from openapi_to_mcp.mapping.output_schema import _has_unsafe_conversion
from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema
from openapi_to_mcp.schema.dialects import check_schema_dialects
from openapi_to_mcp.schema.fidelity import check_schema_fidelity

_STREAM_TYPES = {
    "application/x-ndjson",
    "application/ndjson",
    "application/json-seq",
    "text/event-stream",
}


def map_response_media(  # noqa: C901, PLR0912, PLR0915
    operation: dict[str, Any], spec: dict[str, Any]
) -> list[dict[str, Any]]:
    """Collect local response media entries, omitting unsafe optional codecs."""
    result: list[dict[str, Any]] = []
    responses = operation.get("responses")
    if not isinstance(responses, dict):
        return result
    for status, response_value in responses.items():
        if not isinstance(status, str) or not (
            status.lower() in {"2xx", "default"}
            or (
                len(status) == 3  # noqa: PLR2004
                and status.isascii()
                and status.isdigit()
                and status.startswith("2")
            )
        ):
            continue
        try:
            response = resolve_local(spec, response_value)
        except ValueError:
            result.append({"status": status, "mediaType": ""})
            continue
        content = response.get("content")
        if not isinstance(content, dict) or not content:
            result.append({"status": status, "mediaType": ""})
            continue
        before = len(result)
        for media_type, media_value in content.items():
            if not isinstance(media_type, str):
                continue
            try:
                media = resolve_local(spec, media_value)
            except ValueError:
                continue
            essence = media_type.partition(";")[0].strip().lower()
            if not essence or "*" in essence:
                continue
            entry: dict[str, Any] = {"status": status, "mediaType": essence}
            if essence in _STREAM_TYPES and "itemSchema" in media:
                raw = media["itemSchema"]
                if not isinstance(raw, (dict, bool)):
                    entry["itemSchemaUnsupported"] = True
                    result.append(entry)
                    continue
                try:
                    check_schema_fidelity(raw, spec)
                    if isinstance(raw, dict) and _has_unsafe_conversion(
                        raw,
                        lambda ref: resolve_local(spec, {"$ref": ref}),
                        set(),
                        directional=False,
                        modern=True,
                    ):
                        raise SchemaError("Unsupported response item schema")  # noqa: TRY301
                    entry["itemSchema"] = openapi_schema_to_json_schema(
                        raw, spec, raise_on_error=True, direction="response"
                    )
                except SchemaError, ValueError:
                    entry["itemSchemaUnsupported"] = True
            if media.get("x-mcp-xml") is True and (
                essence in {"application/xml", "text/xml"} or essence.endswith("+xml")
            ):
                try:
                    raw = media.get("schema")
                    layout = normalize_xml_schema(spec, raw)
                    projection = _xml_response_projection(raw, spec)
                except XmlCodecError, SchemaError, ValueError:
                    pass
                else:
                    entry["xml"] = layout
                    entry["xmlSchema"] = projection
            result.append(entry)
        if len(result) == before:
            result.append({"status": status, "mediaType": ""})
    return result


def _without_xml(value: object) -> object:
    """Strip XML annotations at schema positions only for fidelity checks."""
    if not isinstance(value, dict):
        return value
    result = {key: item for key, item in value.items() if key != "xml"}
    if isinstance(result.get("properties"), dict):
        result["properties"] = {
            key: _without_xml(item) for key, item in result["properties"].items()
        }
    for key in ("items", "additionalProperties"):
        if key in result:
            result[key] = _without_xml(result[key])
    return result


def _xml_response_projection(schema: object, spec: dict[str, Any]) -> dict[str, Any]:
    """Convert only XML response schemas with understood validation semantics."""
    version = str(spec.get("openapi", ""))
    if not isinstance(schema, dict) or not version.startswith(("3.0.", "3.1.", "3.2.")):
        raise XmlCodecError("Unsupported XML response schema version.")
    check_schema_dialects(schema, spec)
    check_schema_fidelity(schema, spec)
    projected = _without_xml(schema)
    if not isinstance(projected, dict) or _has_unsafe_conversion(
        projected,
        lambda ref: _without_xml(resolve_local(spec, {"$ref": ref})),
        set(),
        directional=version.startswith("3.0."),
        modern=version.startswith(("3.1.", "3.2.")),
    ):
        raise XmlCodecError("Unsupported XML response validation semantics.")
    return openapi_schema_to_json_schema(
        schema, spec, raise_on_error=True, direction="response"
    )


_SAFE_RESPONSE_HEADERS = frozenset(
    {"cache-control", "content-language", "etag", "last-modified", "retry-after"}
)


def map_response_headers(operation: dict[str, Any]) -> list[str]:
    """Return only explicitly requested, non-sensitive response headers."""
    requested = operation.get("x-mcp-response-headers")
    if not isinstance(requested, list):
        return []
    return sorted(
        {
            value.lower()
            for value in requested
            if isinstance(value, str) and value.lower() in _SAFE_RESPONSE_HEADERS
        }
    )
