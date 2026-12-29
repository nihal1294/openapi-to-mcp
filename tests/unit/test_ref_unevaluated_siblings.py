"""Local references retain evaluation annotations for sibling assertions."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.mapping.mapper import Mapper
from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema


@pytest.mark.parametrize("version", ["3.1.0", "3.2.1"])
@pytest.mark.parametrize(
    ("target", "siblings", "valid", "invalid"),
    [
        (
            {
                "type": "object",
                "properties": {"x": {"type": "integer"}},
                "required": ["x"],
            },
            {"unevaluatedProperties": False},
            [{"x": 1}],
            [{}, {"x": "bad"}, {"x": 1, "extra": 2}],
        ),
        (
            {"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer"}]},
            {"unevaluatedItems": False},
            [[], ["a"], ["a", 2]],
            [[1], ["a", "bad"], ["a", 2, 3]],
        ),
        (
            {
                "type": "object",
                "properties": {"x": {"type": "integer"}},
                "required": ["x"],
                "additionalProperties": False,
            },
            {"properties": {"y": {"type": "integer"}}},
            [{"x": 1}],
            [{}, {"x": "bad"}, {"x": 1, "y": 2}],
        ),
        (
            {"type": "object", "properties": {"x": {"type": "integer"}}},
            {
                "allOf": [{"properties": {"y": {"type": "string"}}}],
                "unevaluatedProperties": False,
            },
            [{"x": 1, "y": "ok"}],
            [{"x": 1, "y": 2}, {"x": 1, "extra": 2}],
        ),
    ],
)
def test_reference_siblings_apply_with_mapper(
    version: str, target: dict, siblings: dict, valid: list, invalid: list
) -> None:
    source = {"$ref": "#/components/schemas/Value", **siblings}
    spec = {
        "openapi": version,
        "info": {"title": "Schema test", "version": "1"},
        "components": {"schemas": {"Value": target}},
        "paths": {
            "/test": {
                "post": {
                    "operationId": "test",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": source}},
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    direct = Draft202012Validator(
        openapi_schema_to_json_schema(source, spec, raise_on_error=True)
    )
    tool = Draft202012Validator(Mapper(spec=spec).map_tools()[0]["inputSchema"])
    for value in valid:
        assert direct.is_valid(value), value
        assert tool.is_valid({"requestBody": value}), value
    for value in invalid:
        assert not direct.is_valid(value), value
        assert not tool.is_valid({"requestBody": value}), value
