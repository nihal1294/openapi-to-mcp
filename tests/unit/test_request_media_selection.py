"""Request media selection preserves each representation's contract."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common.form_media import normalize_form_media
from openapi_to_mcp.mapping.request_media import normalize_request_media


def _body(content: dict) -> dict:
    return {"required": True, "content": content}


def test_multiple_media_require_explicit_choice_and_matching_value() -> None:
    content = {
        "application/json": {
            "schema": {"type": "object", "properties": {"id": {"type": "integer"}}}
        },
        "text/plain": {"schema": {"type": "string"}},
    }
    body = _body(content)
    original = deepcopy(body)
    schema, metadata = normalize_request_media({"openapi": "3.2.0"}, body)
    validator = Draft202012Validator(schema)
    assert validator.is_valid({"contentType": "application/json", "value": {"id": 1}})
    assert validator.is_valid({"contentType": "text/plain", "value": "hi"})
    assert not validator.is_valid({"contentType": "text/plain", "value": {"id": 1}})
    assert not validator.is_valid({"id": 1})
    assert set(metadata["variants"]) == set(content)
    assert metadata["selection"] is True
    assert body == original


def test_single_json_preserves_legacy_input_and_metadata() -> None:
    schema, metadata = normalize_request_media(
        {"openapi": "3.1.0"},
        _body({"application/json": {"schema": {"type": "string"}, "example": "hi"}}),
    )
    assert schema == {"type": "string", "examples": ["hi"]}
    assert metadata == {"required": True, "content_type": "application/json"}


def test_local_media_and_example_references_are_resolved() -> None:
    spec = {
        "openapi": "3.2.0",
        "components": {
            "mediaTypes": {
                "Text": {
                    "schema": {"type": "string"},
                    "examples": {"eg": {"$ref": "#/components/examples/Text"}},
                }
            },
            "examples": {"Text": {"value": "hello"}},
        },
    }
    schema, _ = normalize_request_media(
        spec, _body({"text/plain": {"$ref": "#/components/mediaTypes/Text"}})
    )
    assert schema["examples"] == ["hello"]


def test_binary_is_bounded_and_not_confused_with_json_string() -> None:
    binary = {"schema": {"type": "string", "format": "binary"}}
    schema, metadata = normalize_request_media(
        {"openapi": "3.0.3"}, _body({"application/octet-stream": binary})
    )
    assert metadata["kind"] == "binary"
    validator = Draft202012Validator(schema)
    assert validator.is_valid({"base64": "AAEC"})
    assert not validator.is_valid({"base64": "-bad"})
    assert not validator.is_valid("AAEC")
    schema, metadata = normalize_request_media(
        {"openapi": "3.0.3"}, _body({"application/json": binary})
    )
    assert schema["type"] == "string"
    assert "kind" not in metadata


def test_unknown_alternative_does_not_fall_back_to_first() -> None:
    with pytest.raises(ValueError, match="Unsupported request media"):
        normalize_request_media(
            {"openapi": "3.2.0"},
            _body(
                {
                    "application/json": {"schema": {"type": "string"}},
                    "image/png": {"schema": {"type": "object"}},
                }
            ),
        )


def test_modern_raw_binary_is_untyped_and_does_not_decode_encoded_strings() -> None:
    spec = {"openapi": "3.2.0"}
    schema, metadata = normalize_request_media(
        spec, _body({"application/octet-stream": {"schema": {}}})
    )
    assert schema["properties"]["base64"]["type"] == "string"
    assert metadata["kind"] == "binary"
    with pytest.raises(ValueError, match="Unsupported request media"):
        normalize_request_media(
            spec,
            _body(
                {
                    "application/octet-stream": {
                        "schema": {"type": "string", "contentEncoding": "base64"}
                    }
                }
            ),
        )
    with pytest.raises(ValueError, match="Unsupported request media"):
        normalize_request_media(
            spec,
            _body(
                {
                    "application/octet-stream": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                }
            ),
        )


def test_form_arrays_of_json_objects_and_composed_object_fields() -> None:
    field = {"type": "object", "properties": {"name": {"type": "string"}}}
    media = {
        "schema": {
            "type": "object",
            "allOf": [
                {"type": "object", "properties": {"object": field}},
                {
                    "type": "object",
                    "properties": {"items": {"type": "array", "items": field}},
                },
            ],
        }
    }
    normalized = normalize_form_media({"openapi": "3.2.0"}, media)
    assert normalized["fields"]["object"]["contentType"] == "application/json"
    assert normalized["fields"]["items"]["itemKind"] == "object"
    assert normalized["fields"]["items"]["contentType"] == "application/json"
    media["encoding"] = {"items": {"style": "form"}}
    with pytest.raises(ValueError, match="Styled form arrays"):
        normalize_form_media({"openapi": "3.2.0"}, media)
