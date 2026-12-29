"""Per-tool recursive schemas retain their source assertions."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.registry import SchemaRegistry


def recursive_spec() -> dict:
    return {
        "openapi": "3.1.0",
        "components": {
            "schemas": {
                "Node": {
                    "$anchor": "node",
                    "type": "object",
                    "properties": {
                        "value": {"type": "integer"},
                        "next": {"$ref": "#node", "description": "next node"},
                    },
                    "required": ["value"],
                    "additionalProperties": False,
                }
            }
        },
    }


def test_recursive_schemas_share_definitions_within_one_tool() -> None:
    spec = recursive_spec()
    registry = SchemaRegistry(spec)
    first = registry.convert({"$ref": "#/components/schemas/Node"})
    second = registry.convert({"$ref": "#node"})
    tool = {"type": "object", "properties": {"first": first, "second": second}}
    registry.attach(tool)
    assert len(tool["$defs"]) == 1
    check = Draft202012Validator(tool)
    assert check.is_valid({"first": {"value": 1, "next": {"value": 2}}})
    assert not check.is_valid({"first": {"value": 1, "next": {"value": "bad"}}})
    assert not check.is_valid({"second": {"value": 1, "extra": 2}})


def test_recursive_reference_siblings_are_enforced() -> None:
    spec = recursive_spec()
    spec["components"]["schemas"]["Node"]["properties"]["next"] = {
        "$ref": "#node",
        "properties": {"value": {"minimum": 5}},
    }
    registry = SchemaRegistry(spec)
    source = registry.convert({"$ref": "#node"})
    tool = {"properties": {"body": source}}
    registry.attach(tool)
    check = Draft202012Validator(tool)
    assert check.is_valid({"body": {"value": 1, "next": {"value": 5}}})
    assert not check.is_valid({"body": {"value": 1, "next": {"value": 4}}})


@pytest.mark.parametrize(
    "cycle",
    [
        {"$ref": "#/components/schemas/Bad"},
        {"allOf": [{"$ref": "#/components/schemas/Bad"}]},
    ],
)
def test_nonprogressing_recursion_is_diagnosed(cycle: dict) -> None:
    spec = {"openapi": "3.1.0", "components": {"schemas": {"Bad": cycle}}}
    with pytest.raises(SchemaError, match="without descending"):
        SchemaRegistry(spec).convert({"$ref": "#/components/schemas/Bad"})


def test_non_recursive_schemas_keep_existing_conversion() -> None:
    registry = SchemaRegistry({"openapi": "3.1.0"})
    assert registry.convert({"type": "array", "items": {"type": "string"}}) == {
        "type": "array",
        "items": {"type": "string"},
    }
    root = {"type": "object"}
    registry.attach(root)
    assert "$defs" not in root


def test_existing_definitions_are_not_overwritten() -> None:
    registry = SchemaRegistry(recursive_spec())
    registry.convert({"$ref": "#node"})
    key = next(iter(registry.definitions))
    with pytest.raises(SchemaError, match="conflict"):
        registry.attach({"$defs": {key: False}})


def test_dynamic_refs_to_static_anchors_are_diagnosed() -> None:
    with pytest.raises(SchemaError, match="dynamic anchor"):
        SchemaRegistry(recursive_spec()).convert({"$dynamicRef": "#node"})


def test_recursive_ref_sibling_unevaluated_properties_sees_target_annotations() -> None:
    spec = recursive_spec()
    del spec["components"]["schemas"]["Node"]["additionalProperties"]
    registry = SchemaRegistry(spec)
    converted = registry.convert({"$ref": "#node", "unevaluatedProperties": False})
    tool = {"properties": {"body": converted}}
    registry.attach(tool)
    check = Draft202012Validator(tool)
    assert check.is_valid({"body": {"value": 1, "next": {"value": 2}}})
    assert not check.is_valid({"body": {"value": 1, "extra": 2}})


def test_recursive_definition_count_is_bounded() -> None:
    schemas = {
        f"Node{index}": {
            "properties": {
                "next": {"$ref": f"#/components/schemas/Node{(index + 1) % 70}"}
            }
        }
        for index in range(70)
    }
    spec = {"openapi": "3.1.0", "components": {"schemas": schemas}}
    with pytest.raises(SchemaError, match="definition limit"):
        SchemaRegistry(spec).convert({"$ref": "#/components/schemas/Node0"})
