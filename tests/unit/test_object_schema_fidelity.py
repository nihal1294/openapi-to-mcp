"""Object constraints retain JSON Schema behavior through conversion."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.schema.converter import openapi_schema_to_json_schema


def test_nested_object_constraints_are_preserved() -> None:
    spec = {"openapi": "3.1.0", "components": {"schemas": {"Text": {"type": "string"}}}}
    source = {
        "type": "object",
        "minProperties": 1,
        "maxProperties": 2,
        "patternProperties": {"^x-": {"$ref": "#/components/schemas/Text"}},
        "additionalProperties": False,
        "propertyNames": {"pattern": "^x-"},
        "dependentRequired": {"x-a": ["x-b"]},
        "dependentSchemas": {"x-a": {"properties": {"x-b": {"const": "ok"}}}},
    }
    result = openapi_schema_to_json_schema(source, spec)
    Draft202012Validator.check_schema(result)
    validator = Draft202012Validator(result)
    for valid in ({"x-b": "ok"}, {"x-a": "hi", "x-b": "ok"}):
        assert validator.is_valid(valid)
    for invalid in (
        {},
        {"other": "v"},
        {"x-a": "hi"},
        {"x-a": "hi", "x-b": "bad"},
        {"x-a": 1, "x-b": "ok"},
        {"x-a": "a", "x-b": "ok", "x-c": "c"},
    ):
        assert not validator.is_valid(invalid), invalid


@pytest.mark.parametrize("version", ["3.1.0", "3.2.1"])
def test_untyped_object_keywords_do_not_reject_non_objects(version: str) -> None:
    source = {
        "properties": {"name": {"type": "string"}},
        "required": ["name"],
        "propertyNames": {"pattern": "^n"},
    }
    result = openapi_schema_to_json_schema(source, {"openapi": version})
    assert "type" not in result
    validator = Draft202012Validator(result)
    assert validator.is_valid(42)
    assert not validator.is_valid({})
    assert validator.is_valid({"name": "a"})


@pytest.mark.parametrize(
    ("version", "direction", "expected"),
    [
        ("3.0.3", "request", ["secret", "normal"]),
        ("3.0.3", "response", ["id", "normal"]),
        ("3.1.0", "request", ["id", "secret", "normal"]),
        ("3.2.1", "response", ["id", "secret", "normal"]),
    ],
)
def test_direction_and_local_reference(
    version: str, direction: str, expected: list[str]
) -> None:
    spec = {
        "openapi": version,
        "components": {
            "schemas": {
                "ID": {"type": "integer", "readOnly": True},
                "Alias": {"$ref": "#/components/schemas/ID"},
            }
        },
    }
    source = {
        "type": "object",
        "properties": {
            "id": {"$ref": "#/components/schemas/Alias"},
            "secret": {"type": "string", "writeOnly": True},
            "normal": {"type": "boolean"},
        },
        "required": ["id", "secret", "normal"],
    }
    result = openapi_schema_to_json_schema(source, spec, direction=direction)
    assert result["required"] == expected
    assert result["properties"]["id"]["type"] == "integer"
    assert result["properties"]["secret"]["type"] == "string"
    assert not Draft202012Validator(result).is_valid(
        {"id": "bad", "secret": "s", "normal": True}
    )


def test_invalid_direction_is_rejected() -> None:
    with pytest.raises(ValueError, match="direction"):
        openapi_schema_to_json_schema({}, {}, direction="sideways")


def test_object_and_array_keywords_do_not_force_an_instance_type() -> None:
    source = {
        "properties": {"name": {"type": "string"}},
        "items": {"type": "integer"},
    }
    converted = openapi_schema_to_json_schema(source, {"openapi": "3.1.2"})
    for value in ({}, {"name": 1}, [1], ["bad"], "ok", False):
        assert Draft202012Validator(converted).is_valid(value) == Draft202012Validator(
            source
        ).is_valid(value)


@pytest.mark.parametrize("target", [{}, {"type": "array"}])
def test_items_beside_reference_preserve_only_declared_type(target: dict) -> None:
    spec = {"openapi": "3.1.2", "components": {"schemas": {"Value": target}}}
    source = {"$ref": "#/components/schemas/Value", "items": {"type": "integer"}}
    result = openapi_schema_to_json_schema(source, spec)
    validator = Draft202012Validator(result)
    assert validator.is_valid({}) == ("type" not in target)
    assert validator.is_valid([1])
    assert not validator.is_valid(["invalid"])


def test_untyped_string_and_number_constraints_in_object_positions() -> None:
    source = {
        "type": "object",
        "propertyNames": {"pattern": "^x-"},
        "patternProperties": {"^x-": {"minimum": 2, "minLength": 3}},
        "dependentSchemas": {"x-start": {"required": ["x-stop"]}},
    }
    spec = {"openapi": "3.1.2"}
    converted = openapi_schema_to_json_schema(source, spec)
    for sample in (
        {"bad": 2},
        {"x-k": 1},
        {"x-k": "ab"},
        {"x-start": 2},
        {"x-start": "abc", "x-stop": 2},
        {"x-k": True},
    ):
        assert Draft202012Validator(converted).is_valid(sample) == Draft202012Validator(
            source
        ).is_valid(sample)


@pytest.mark.parametrize("version", ["3.1.2", "3.2.1"])
@pytest.mark.parametrize(
    ("target", "sibling", "values"),
    [
        ({"type": "integer", "minimum": 5}, {"minimum": 0}, [1, 5, 5.5]),
        ({"type": "integer", "minimum": 0}, {"minimum": 5}, [1, 5, 5.5]),
        ({"type": "string", "pattern": "^x"}, {"pattern": "z$"}, ["x", "z", "xz"]),
        (
            {"required": ["a"]},
            {"required": ["b"]},
            [{"a": 1}, {"b": 1}, {"a": 1, "b": 1}],
        ),
        ({"allOf": [{"minimum": 3}]}, {"allOf": [{"maximum": 5}]}, [1, 4, 7]),
        (
            {"properties": {"a": {}}, "additionalProperties": False},
            {"properties": {"b": {}}},
            [{"a": 1}, {"b": 1}, {}],
        ),
    ],
)
def test_reference_and_sibling_assertions_both_apply(
    version: str, target: dict, sibling: dict, values: list
) -> None:
    spec = {"openapi": version, "components": {"schemas": {"Value": target}}}
    source = {"$ref": "#/components/schemas/Value", "description": "local", **sibling}
    converted = openapi_schema_to_json_schema(source, spec)
    assert converted["description"] == "local"
    expected = Draft202012Validator({"allOf": [target, sibling]})
    actual = Draft202012Validator(converted)
    for value in values:
        assert actual.is_valid(value) == expected.is_valid(value)


def test_reference_examples_are_not_promoted_past_sibling_constraints() -> None:
    from openapi_to_mcp.mapping.tool_examples import build_input_examples  # noqa: PLC0415

    target = {"type": "integer", "enum": [1, 2], "default": 1}
    spec = {"openapi": "3.1.2", "components": {"schemas": {"Value": target}}}
    source = {"$ref": "#/components/schemas/Value", "enum": [2]}
    converted = openapi_schema_to_json_schema(source, spec)
    inputs = {"type": "object", "properties": {"count": converted}}
    examples = build_input_examples(inputs)
    assert all(Draft202012Validator(inputs).is_valid(e) for e in examples or [])
    assert Draft202012Validator(converted).is_valid(2)
    assert not Draft202012Validator(converted).is_valid(1)
