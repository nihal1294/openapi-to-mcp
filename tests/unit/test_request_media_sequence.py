"""Planning sequential JSON request bodies."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.mapping.request_media import normalize_request_media
from openapi_to_mcp.schema.registry import SchemaRegistry


def body(media_type: str, media: dict) -> dict:
    return {"required": True, "content": {media_type: media}}


@pytest.mark.parametrize(
    "media_type", ["application/x-ndjson", "application/ndjson", "application/json-seq"]
)
def test_item_schema_becomes_bounded_array(media_type: str) -> None:
    spec = {
        "openapi": "3.2.0",
        "components": {
            "schemas": {
                "Item": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {"id": {"type": "integer"}},
                }
            }
        },
    }
    source = body(media_type, {"itemSchema": {"$ref": "#/components/schemas/Item"}})
    original = deepcopy(source)
    registry = SchemaRegistry(spec)
    schema, metadata = normalize_request_media(spec, source, registry=registry)
    registry.attach(schema)
    validator = Draft202012Validator(schema)
    assert validator.is_valid([{"id": 7}, {"id": 8}])
    assert not validator.is_valid([{"id": "wrong"}])
    assert not validator.is_valid([{"id": 1}] * 1025)
    assert metadata["kind"] == "sequence"
    assert metadata["sequenceFormat"] == (
        "json-seq" if media_type.endswith("json-seq") else "ndjson"
    )
    assert source == original


def test_recursive_item_schema_uses_tool_registry() -> None:
    spec = {
        "openapi": "3.2.0",
        "components": {
            "schemas": {
                "Node": {
                    "type": "object",
                    "properties": {"next": {"$ref": "#/components/schemas/Node"}},
                }
            }
        },
    }
    registry = SchemaRegistry(spec)
    schema, _ = normalize_request_media(
        spec,
        body(
            "application/json-seq",
            {"itemSchema": {"$ref": "#/components/schemas/Node"}},
        ),
        registry=registry,
    )
    registry.attach(schema)
    validator = Draft202012Validator(schema)
    assert validator.is_valid([{"next": {"next": {}}}])
    assert not validator.is_valid([{"next": 2}])


@pytest.mark.parametrize(
    "media",
    [
        {"itemSchema": {"type": "string"}, "schema": {"type": "array"}},
        {"itemSchema": {"type": "string"}, "itemEncoding": {}},
        {"itemSchema": "invalid"},
    ],
)
def test_unsupported_sequence_is_rejected(media: dict) -> None:
    with pytest.raises(ValueError, match="Sequential request"):
        normalize_request_media(
            {"openapi": "3.2.0"}, body("application/json-seq", media)
        )


def test_sequence_is_gated_to_32_and_no_schema_raw_binary_is_supported() -> None:
    with pytest.raises(ValueError, match="Unsupported sequential"):
        normalize_request_media(
            {"openapi": "3.1.0"}, body("application/json-seq", {"itemSchema": {}})
        )
    schema, metadata = normalize_request_media(
        {"openapi": "3.2.0"}, body("application/octet-stream", {})
    )
    assert schema["properties"]["base64"]["type"] == "string"
    assert metadata["kind"] == "binary"
