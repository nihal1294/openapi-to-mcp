"""Definitions are declarations, not automatically applied subschemas."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.registry import SchemaRegistry


@pytest.mark.parametrize("declaration", ["$defs", "definitions"])
def test_declaration_back_reference_does_not_create_same_value_cycle(
    declaration: str,
) -> None:
    node = {
        "$anchor": "node",
        "type": "object",
        declaration: {"self": {"$ref": "#node"}},
        "properties": {"value": {"type": "integer"}, "next": {"$ref": "#node"}},
    }
    spec = {"openapi": "3.1.0", "components": {"schemas": {"Node": node}}}
    registry = SchemaRegistry(spec)
    result = registry.convert({"$ref": "#node"})
    tool = {"properties": {"input": result}}
    registry.attach(tool)
    check = Draft202012Validator(tool)
    assert check.is_valid({"input": {"next": {}}})
    assert check.is_valid({"input": {"next": {"value": 2}}})
    assert not check.is_valid({"input": {"next": {"value": "bad"}}})


@pytest.mark.parametrize("declaration", ["$defs", "definitions"])
@pytest.mark.parametrize("case", ["unused", "used"])
def test_unreferenced_same_value_cycle_does_not_block_generation(
    declaration: str, case: str
) -> None:
    ref = f"#/components/schemas/Node/{declaration}/loop"
    node = {"type": "object", declaration: {"loop": {"$ref": ref}}}
    if case == "used":
        node["properties"] = {"item": {"$ref": ref}}
    spec = {"openapi": "3.1.0", "components": {"schemas": {"Node": node}}}
    registry = SchemaRegistry(spec)
    if case == "used":
        with pytest.raises(SchemaError, match="without descending"):
            registry.convert({"$ref": "#/components/schemas/Node"})
    else:
        converted = registry.convert({"$ref": "#/components/schemas/Node"})
        assert Draft202012Validator(converted).is_valid({})
        assert not registry.definitions


def test_referenced_declaration_cannot_hide_same_value_cycle() -> None:
    node = {
        "$anchor": "node",
        "$defs": {"self": {"$ref": "#node"}},
        "allOf": [{"$ref": "#/components/schemas/Node/$defs/self"}],
        "properties": {"next": {"$ref": "#node"}},
    }
    spec = {"openapi": "3.1.0", "components": {"schemas": {"Node": node}}}
    with pytest.raises(SchemaError, match="without descending"):
        SchemaRegistry(spec).convert({"$ref": "#node"})


def test_content_schema_annotation_is_not_evaluated_automatically() -> None:
    node = {"$anchor": "node", "type": "string", "contentSchema": {"$ref": "#node"}}
    spec = {"openapi": "3.1.0", "components": {"schemas": {"Node": node}}}
    registry = SchemaRegistry(spec)
    converted = registry.convert({"$ref": "#node"})
    assert Draft202012Validator(converted).is_valid("example")
    assert not Draft202012Validator(converted).is_valid(7)
    assert not registry.definitions
