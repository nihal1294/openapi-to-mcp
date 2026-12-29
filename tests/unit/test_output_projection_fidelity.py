"""Output schemas preserve eligible modern response constraints."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.mapping.output_schema import extract_output_schema


def _extract(
    schema: dict, version: str = "3.1.0", refs: dict | None = None
) -> dict | None:
    response = {"content": {"application/json": {"schema": schema}}}
    return extract_output_schema(
        {"responses": {"200": response}},
        {"openapi": version, "components": {"schemas": refs or {}}},
        lambda ref: (refs or {}).get(ref.rsplit("/", 1)[-1], {}),
    )


@pytest.mark.parametrize("version", ["3.1.0", "3.2.0"])
def test_tuple_and_write_only_annotation_preserve_validation(version: str) -> None:
    schema = {
        "type": "object",
        "properties": {
            "secret": {"type": "string", "writeOnly": True},
            "tuple": {
                "type": "array",
                "prefixItems": [{"$ref": "#/components/schemas/Text"}, True],
                "items": False,
            },
        },
        "required": ["secret", "tuple"],
    }
    result = _extract(schema, version, {"Text": {"type": "string"}})
    assert result is not None
    Draft202012Validator.check_schema(result)
    validator = Draft202012Validator(result)
    assert validator.is_valid({"secret": "s", "tuple": ["x", 1]})
    for value in (
        {"tuple": []},
        {"secret": "s", "tuple": [1]},
        {"secret": "s", "tuple": ["x", 1, 2]},
    ):
        assert not validator.is_valid(value)


@pytest.mark.parametrize(
    "prefix", [[], {}, [5], [{"not": {}}], [{"$ref": "https://example.com/schema"}]]
)
def test_unsafe_tuple_children_are_omitted(prefix: object) -> None:
    schema = {
        "type": "object",
        "properties": {"v": {"type": "array", "prefixItems": prefix}},
    }
    assert _extract(schema) is None


def test_prefix_items_are_not_enabled_for_openapi_30() -> None:
    schema = {
        "type": "object",
        "properties": {"v": {"type": "array", "prefixItems": [{"type": "string"}]}},
    }
    assert _extract(schema, "3.0.4") is None


def test_unsafe_reference_in_tuple_is_omitted() -> None:
    schema = {
        "type": "object",
        "properties": {
            "v": {
                "type": "array",
                "prefixItems": [{"$ref": "#/components/schemas/Bad"}],
            }
        },
    }
    assert _extract(schema, refs={"Bad": {"not": {"type": "string"}}}) is None
