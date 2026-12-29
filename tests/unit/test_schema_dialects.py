"""Dialect checks and 2020-12 array assertions."""

import pytest

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema


@pytest.mark.parametrize(
    "dialect",
    [
        "https://json-schema.org/draft/2020-12/schema",
        "https://spec.openapis.org/oas/3.1/dialect/base",
        "https://spec.openapis.org/oas/3.1/dialect/2024-11-10",
        "https://spec.openapis.org/oas/3.2/dialect/2026-02-26",
    ],
)
def test_supported_dialects_are_normalized(dialect: str) -> None:
    schema = {
        "$schema": dialect,
        "type": "array",
        "contains": {"type": "integer"},
        "minContains": 2,
        "maxContains": 3,
    }
    converted = openapi_schema_to_json_schema(schema, {"jsonSchemaDialect": dialect})
    assert converted == {
        "type": "array",
        "contains": {"type": "integer"},
        "minContains": 2,
        "maxContains": 3,
    }


@pytest.mark.parametrize(
    "schema",
    [
        {"$schema": "https://invalid.example/dialect"},
        {"properties": {"x": {"$schema": "https://invalid.example/dialect"}}},
        {"prefixItems": [{"$schema": "https://invalid.example/dialect"}]},
        {"$ref": "#/components/schemas/Bad"},
    ],
)
def test_unknown_nested_and_referenced_dialects_fail(schema: dict) -> None:
    spec = {
        "components": {
            "schemas": {"Bad": {"$schema": "https://invalid.example/dialect"}}
        }
    }
    with pytest.raises(SchemaError, match="Unsupported \\$schema dialect"):
        openapi_schema_to_json_schema(schema, spec)


def test_unknown_default_dialect_fails() -> None:
    with pytest.raises(SchemaError, match="Unsupported jsonSchemaDialect"):
        openapi_schema_to_json_schema({}, {"jsonSchemaDialect": "unknown"})


def test_annotation_data_is_not_interpreted_as_schemas() -> None:
    value = {"$schema": "data", "properties": {"x": {"$schema": "also data"}}}
    assert openapi_schema_to_json_schema({"const": value, "default": value}, {}) == {
        "const": value,
        "default": value,
    }


@pytest.mark.parametrize(
    "ref", ["#/missing", "#/schemas/-1", "#/schemas/00", "other.json#/value"]
)
def test_unresolvable_input_cannot_become_permissive(ref: str) -> None:
    with pytest.raises(SchemaError, match="reference"):
        openapi_schema_to_json_schema({"$ref": ref}, {"schemas": [True]})


def test_explicit_supported_schema_overrides_document_default() -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "array",
        "items": {"type": "string"},
    }
    assert openapi_schema_to_json_schema(
        schema, {"jsonSchemaDialect": "urn:unknown"}
    ) == {"type": "array", "items": {"type": "string"}}
