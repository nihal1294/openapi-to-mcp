"""XML planning rejects values that the runtime cannot encode as XML."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common import MappingError
from openapi_to_mcp.common.xml_codec import XmlCodecError, normalize_xml_schema
from openapi_to_mcp.mapping.mapper import Mapper
from openapi_to_mcp.mapping.request_media import normalize_request_media


def _body(schema: dict) -> dict:
    return {"required": True, "content": {"application/xml": {"schema": schema}}}


def _object(child: dict) -> dict:
    return {"type": "object", "xml": {"name": "root"}, "properties": {"value": child}}


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "string", "nullable": True, "xml": {"name": "root"}},
        _object({"type": "string", "nullable": True}),
        _object({"type": "array", "items": {"type": "integer", "nullable": True}}),
        _object({"$ref": "#/components/schemas/Value"}),
        {"$ref": "#/components/schemas/Value"},
    ],
)
def test_oas30_nullable_xml_rejected_before_input_schema(schema: dict) -> None:
    spec = {
        "openapi": "3.0.4",
        "components": {"schemas": {"Value": {"type": "string", "nullable": True}}},
    }
    original = deepcopy(schema)
    with pytest.raises(XmlCodecError, match="Nullable XML"):
        normalize_request_media(spec, _body(schema))
    assert schema == original


def test_oas30_nullable_xml_fails_tool_mapping() -> None:
    spec = {
        "openapi": "3.0.4",
        "info": {"title": "API", "version": "1"},
        "paths": {
            "/item": {
                "post": {
                    "operationId": "createItem",
                    "requestBody": _body(_object({"type": "string", "nullable": True})),
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }
    with pytest.raises(MappingError, match="Nullable XML"):
        Mapper(spec=spec).map_tools()


@pytest.mark.parametrize("version", ["3.1.1", "3.2.1"])
def test_modern_nullable_annotation_does_not_admit_null(version: str) -> None:
    schema = _object({"type": "string", "nullable": True})
    projected, metadata = normalize_request_media({"openapi": version}, _body(schema))
    assert metadata["kind"] == "xml"
    assert Draft202012Validator(projected).is_valid({"value": "text"})
    assert not Draft202012Validator(projected).is_valid({"value": None})


@pytest.mark.parametrize("version", ["3.1.1", "3.2.1"])
@pytest.mark.parametrize("kind", [["string", "null"], ["null", "string"], ["null"]])
def test_modern_null_type_unions_are_rejected(version: str, kind: list[str]) -> None:
    with pytest.raises(XmlCodecError, match="supported explicit type"):
        normalize_request_media({"openapi": version}, _body(_object({"type": kind})))


@pytest.mark.parametrize("version", ["3.1.1", "3.2.1"])
def test_modern_single_type_array_remains_usable(version: str) -> None:
    schema = _object({"type": ["string"]})
    projected, metadata = normalize_request_media({"openapi": version}, _body(schema))
    assert metadata["xml"]["properties"]["value"]["kind"] == "string"
    assert Draft202012Validator(projected).is_valid({"value": "text"})
    assert not Draft202012Validator(projected).is_valid({"value": None})


def test_oas30_nullable_false_and_literal_metadata_are_not_rejected() -> None:
    schema = {
        "type": "object",
        "nullable": False,
        "xml": {"name": "root"},
        "default": {"nullable": True},
        "properties": {"value": {"type": "string", "nullable": False}},
    }
    assert normalize_xml_schema({"openapi": "3.0.4"}, schema)["kind"] == "object"
