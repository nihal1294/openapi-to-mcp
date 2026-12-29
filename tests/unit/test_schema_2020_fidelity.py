"""2020-12 constraints retain their source applicability and fail closed."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema

SPEC = {"openapi": "3.1.0"}


def converted(schema) -> dict:
    return openapi_schema_to_json_schema(schema, SPEC, raise_on_error=True)


def test_tuple_tails_booleans_and_typeless_applicability() -> None:
    schema = {
        "prefixItems": [{"type": "string"}, False, True],
        "items": {"type": "integer"},
    }
    result = converted(schema)
    assert "type" not in result
    check = Draft202012Validator(result)
    for valid in ("not an array", [], ["a"], ["a", 1]):
        assert check.is_valid(valid) == (valid != ["a", 1])
    allowed = converted(
        {"prefixItems": [{"type": "string"}, True], "items": {"type": "integer"}}
    )
    check = Draft202012Validator(allowed)
    assert check.is_valid(["a", None, 4])
    assert not check.is_valid(["a", None, "bad"])
    assert not Draft202012Validator(
        converted({"prefixItems": [True], "items": False})
    ).is_valid([1, 2])


def test_conditional_unevaluated_and_dependent_keywords() -> None:
    schema = {
        "allOf": [{"properties": {"kind": {"const": "x"}}}],
        "if": {"required": ["kind"]},
        "then": {"properties": {"value": {"type": "integer"}}},
        "else": {"properties": {"fallback": {"type": "string"}}},
        "dependentRequired": {"kind": ["value"]},
        "dependentSchemas": {"kind": {"properties": {"extra": {"type": "boolean"}}}},
        "unevaluatedProperties": False,
    }
    check = Draft202012Validator(converted(schema))
    assert check.is_valid({"kind": "x", "value": 1, "extra": True})
    assert check.is_valid({"fallback": "yes"})
    assert not check.is_valid({"kind": "x"})
    assert not check.is_valid({"kind": "x", "value": "bad"})
    assert not check.is_valid({"fallback": "yes", "other": 1})
    assert check.is_valid(123)


def test_unevaluated_items_with_contains() -> None:
    schema = {
        "contains": {"type": "integer"},
        "minContains": 2,
        "unevaluatedItems": False,
    }
    check = Draft202012Validator(converted(schema))
    assert check.is_valid([1, 2])
    assert not check.is_valid([1, "x", 2])
    assert check.is_valid("x")


def test_format_and_discriminator_are_retained_as_annotations() -> None:
    schema = {"format": "private-format", "discriminator": {"propertyName": "kind"}}
    assert converted(schema) == schema


@pytest.mark.parametrize(
    "keyword",
    [
        "$id",
        "$dynamicAnchor",
        "$dynamicRef",
        "$recursiveRef",
        "$vocabulary",
        "dependencies",
    ],
)
def test_unsupported_scoping_is_diagnosed(keyword: str) -> None:
    with pytest.raises(SchemaError, match="Unsupported schema keyword"):
        converted({"properties": {"x": {keyword: "value"}}})


@pytest.mark.parametrize("value", [[], [1], {}, None])
def test_invalid_prefix_items_is_diagnosed(value) -> None:
    with pytest.raises(SchemaError, match="Invalid schema array prefixItems"):
        converted({"prefixItems": value})


def test_local_refs_and_recursive_refs() -> None:
    spec = {
        **SPEC,
        "components": {
            "schemas": {
                "Value": {"type": "integer"},
                "Cycle": {"$ref": "#/components/schemas/Cycle"},
            }
        },
    }
    result = openapi_schema_to_json_schema(
        {"prefixItems": [{"$ref": "#/components/schemas/Value"}], "items": False}, spec
    )
    assert Draft202012Validator(result).is_valid([1])
    assert not Draft202012Validator(result).is_valid(["bad"])
    with pytest.raises(SchemaError, match="Recursive schema"):
        openapi_schema_to_json_schema(
            {"$ref": "#/components/schemas/Cycle"}, spec, raise_on_error=True
        )


def test_non_strict_helper_keeps_legacy_recursive_placeholder() -> None:
    spec = {
        **SPEC,
        "components": {"schemas": {"Cycle": {"$ref": "#/components/schemas/Cycle"}}},
    }
    result = openapi_schema_to_json_schema({"$ref": "#/components/schemas/Cycle"}, spec)
    assert result["description"].startswith("Cyclic reference detected:")
    with pytest.raises(SchemaError, match="Recursive schema"):
        openapi_schema_to_json_schema(
            {"$ref": "#/components/schemas/Cycle"}, spec, raise_on_error=True
        )


def test_local_reference_remains_valid_in_multiple_nested_properties() -> None:
    spec = {**SPEC, "components": {"schemas": {"Value": {"type": "integer"}}}}
    source = {"$ref": "#/components/schemas/Value"}
    first = openapi_schema_to_json_schema(source, spec, raise_on_error=True)
    second = openapi_schema_to_json_schema(source, spec, raise_on_error=True)
    nested = {"type": "object", "properties": {"first": first, "second": second}}
    check = Draft202012Validator(nested)
    assert check.is_valid({"first": 1, "second": 2})
    assert not check.is_valid({"first": "bad", "second": 2})
    assert not check.is_valid({"first": 1, "second": "bad"})


def test_static_local_anchor_is_inlined_in_nested_schemas() -> None:
    spec = {
        **SPEC,
        "components": {
            "schemas": {
                "Positive": {"$anchor": "positive", "type": "integer", "minimum": 1}
            }
        },
    }
    source = {
        "type": "object",
        "properties": {"first": {"$ref": "#positive"}, "second": {"$ref": "#positive"}},
    }
    result = openapi_schema_to_json_schema(source, spec, raise_on_error=True)
    check = Draft202012Validator({"properties": {"body": result}})
    assert check.is_valid({"body": {"first": 1, "second": 2}})
    assert not check.is_valid({"body": {"first": 0}})
    assert not check.is_valid({"body": {"second": "bad"}})


def test_ambiguous_anchor_and_resource_boundaries_are_diagnosed() -> None:
    spec = {
        **SPEC,
        "components": {"schemas": {"A": {"$anchor": "same"}, "B": {"$anchor": "same"}}},
    }
    with pytest.raises(SchemaError, match="Ambiguous local schema anchor"):
        openapi_schema_to_json_schema({"$ref": "#same"}, spec, raise_on_error=True)
    spec["components"]["schemas"]["B"] = {"$id": "https://example.test/schema"}
    with pytest.raises(SchemaError, match="schema \\$id resources"):
        openapi_schema_to_json_schema({"$ref": "#same"}, spec, raise_on_error=True)
