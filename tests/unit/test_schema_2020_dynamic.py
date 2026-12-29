"""A unique dynamic anchor retains 2020-12 validation in a tool schema."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common.exceptions import SchemaError
from openapi_to_mcp.schema.registry import SchemaRegistry


def spec_and_node() -> tuple[dict, dict]:
    node = {
        "$dynamicAnchor": "node",
        "type": "object",
        "properties": {"value": {"type": "integer"}, "next": {"$dynamicRef": "#node"}},
        "required": ["value"],
        "additionalProperties": False,
    }
    return {"openapi": "3.1.0", "components": {"schemas": {"Node": node}}}, node


def test_dynamic_anchor_matches_draft_2020_reference_validator() -> None:
    spec, node = spec_and_node()
    reference = Draft202012Validator(node)
    registry = SchemaRegistry(spec)
    body = registry.convert(node)
    tool = {"type": "object", "properties": {"body": body}}
    registry.attach(tool)
    actual = Draft202012Validator(tool)
    for instance in (
        {"value": 1},
        {"value": 1, "next": {"value": 2}},
        {"value": 1, "next": {"value": "bad"}},
        {"value": 1, "next": {"value": 2, "extra": 3}},
        {"next": {"value": 2}},
    ):
        assert actual.is_valid({"body": instance}) == reference.is_valid(instance)
    assert "$dynamicRef" not in str(tool)
    assert "$dynamicAnchor" not in str(tool)


@pytest.mark.parametrize(
    "ref",
    ["https://example.test/schema#node", "#/$defs/node", "#missing", "#bad/anchor"],
)
def test_unresolvable_or_external_dynamic_references_are_diagnosed(ref: str) -> None:
    spec, node = spec_and_node()
    node["properties"]["next"]["$dynamicRef"] = ref
    with pytest.raises(SchemaError, match="dynamic"):
        SchemaRegistry(spec).convert(node)


def test_duplicate_anchors_and_resource_boundaries_are_diagnosed() -> None:
    spec, node = spec_and_node()
    spec["components"]["schemas"]["Shadow"] = {"$dynamicAnchor": "node"}
    with pytest.raises(SchemaError, match="Ambiguous"):
        SchemaRegistry(spec).convert(node)
    spec["components"]["schemas"]["Shadow"] = {"$id": "https://example.test/resource"}
    with pytest.raises(SchemaError, match="\\$id"):
        SchemaRegistry(spec).convert(node)


def test_dynamic_cycle_without_instance_descent_is_diagnosed() -> None:
    node = {"$dynamicAnchor": "node", "$dynamicRef": "#node"}
    spec = {"openapi": "3.1.0", "components": {"schemas": {"Node": node}}}
    with pytest.raises(SchemaError, match="without descending"):
        SchemaRegistry(spec).convert(node)


def test_dynamic_ref_and_ref_siblings_fail_closed() -> None:
    spec, node = spec_and_node()
    node["properties"]["next"]["$ref"] = "#/components/schemas/Node"
    with pytest.raises(SchemaError, match="siblings"):
        SchemaRegistry(spec).convert(node)


def test_static_reference_can_target_dynamic_anchor() -> None:
    spec, _node = spec_and_node()
    registry = SchemaRegistry(spec)
    root = {"properties": {"body": registry.convert({"$ref": "#node"})}}
    registry.attach(root)
    assert Draft202012Validator(root).is_valid(
        {"body": {"value": 1, "next": {"value": 2}}}
    )
    assert not Draft202012Validator(root).is_valid(
        {"body": {"value": 1, "next": {"value": "bad"}}}
    )


def test_dynamic_anchor_target_with_unknown_dialect_is_diagnosed() -> None:
    spec, node = spec_and_node()
    node["$schema"] = "https://example.test/unknown"
    with pytest.raises(SchemaError, match="Unsupported \\$schema dialect"):
        SchemaRegistry(spec).convert({"$dynamicRef": "#node"})
