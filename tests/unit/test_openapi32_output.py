"""Output contracts for the supported OpenAPI 3.2 JSON response subset."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.mapping.mapper import Mapper

OBJECT = {
    "type": "object",
    "properties": {"count": {"type": "integer", "minimum": 1}},
    "required": ["count"],
    "additionalProperties": False,
}


def _spec(content: dict) -> dict:
    return {
        "openapi": "3.2.1",
        "info": {"title": "Result", "version": "1"},
        "paths": {
            "/result": {
                "query": {
                    "operationId": "lookup",
                    "responses": {"200": {"description": "OK", "content": content}},
                }
            }
        },
    }


def _output(spec: dict) -> dict | None:
    return Mapper(spec=spec).map_tools()[0].get("outputSchema")


@pytest.mark.parametrize("version", ["3.2.0", "3.2.1"])
@pytest.mark.parametrize(
    "dialect",
    [
        None,
        "https://json-schema.org/draft/2020-12/schema",
        "https://spec.openapis.org/oas/3.2/dialect/2025-09-17",
        "https://spec.openapis.org/oas/3.2/dialect/2026-02-26",
    ],
)
def test_object_schema_matches_successes(version: str, dialect: str | None) -> None:
    spec = _spec({"application/vnd.result+json": {"schema": OBJECT}})
    spec["openapi"] = version
    if dialect:
        spec["jsonSchemaDialect"] = dialect
    original = deepcopy(spec)
    output = _output(spec)
    assert output is not None
    Draft202012Validator.check_schema(output)
    validator = Draft202012Validator(output)
    assert validator.is_valid({"count": 1})
    for invalid in ({}, {"count": 0}, {"count": 1, "other": 1}, None, []):
        assert not validator.is_valid(invalid)
    assert spec == original


def test_local_media_reference_and_explicit_schema_dialect() -> None:
    spec = _spec({"application/json": {"$ref": "#/components/mediaTypes/Result"}})
    schema = {**OBJECT, "$schema": "https://json-schema.org/draft/2020-12/schema"}
    spec["components"] = {"mediaTypes": {"Result": {"schema": schema}}}
    output = _output(spec)
    assert output is not None
    Draft202012Validator(output).validate({"count": 2})
    assert "count" in output["required"]
    assert "$schema" in schema
    media = spec["paths"]["/result"]["query"]["responses"]["200"]["content"]
    media["application/json"]["itemSchema"] = OBJECT
    assert _output(spec) is None


@pytest.mark.parametrize(
    "content",
    [
        {"application/json": {"itemSchema": OBJECT}},
        {"application/json": {"schema": OBJECT, "itemSchema": OBJECT}},
        {"application/json-seq": {"schema": OBJECT}},
        {"application/x-ndjson": {"schema": OBJECT}},
        {"text/plain; charset=json": {"schema": OBJECT}},
        {"application/json": {"schema": OBJECT}, "text/plain": {"schema": {}}},
        {"application/json": {"schema": {"$ref": "#/components/schemas/Missing"}}},
        {"application/json": {"$ref": "#/components/mediaTypes/Missing"}},
        {"application/json": {"$ref": "https://example.invalid/media"}},
        {"application/json": {"schema": {**OBJECT, "$schema": "urn:other"}}},
        {"application/json": {"schema": {**OBJECT, "type": ["object", "null"]}}},
        {"application/json": {"schema": {**OBJECT, "unevaluatedProperties": False}}},
        {"application/json": {"schema": {"type": "array", "items": OBJECT}}},
    ],
)
def test_unknown_or_ambiguous_output_keeps_fallback(content: dict) -> None:
    assert _output(_spec(content)) is None


def test_other_dialect_or_future_version_cannot_silently_use_32() -> None:
    spec = _spec({"application/json": {"schema": OBJECT}})
    spec["jsonSchemaDialect"] = "urn:unrecognized"
    assert _output(spec) is None
    del spec["jsonSchemaDialect"]
    path = spec["paths"]["/result"]
    path["get"] = path.pop("query")
    spec["openapi"] = "3.3.0"
    assert _output(spec) is None


def test_legacy_nullable_does_not_widen_shared_schema_or_mutate_document() -> None:
    schema = {
        "type": "object",
        "properties": {"value": {"$ref": "#/components/schemas/Value"}},
    }
    spec = _spec({"application/json": {"schema": schema}})
    value = {"type": ["string"], "nullable": True}
    spec["components"] = {"schemas": {"Value": value}}
    original = deepcopy(spec)
    output = _output(spec)
    assert spec == original
    assert output is not None
    validator = Draft202012Validator(output)
    assert validator.is_valid({"value": "ok"})
    assert not validator.is_valid({"value": None})
