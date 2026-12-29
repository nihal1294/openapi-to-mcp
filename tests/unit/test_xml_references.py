"""XML reference names and all reference hops are handled conservatively."""

from copy import deepcopy

import pytest

from openapi_to_mcp.common.xml_codec import XmlCodecError, normalize_xml_schema
from openapi_to_mcp.mapping.request_media import normalize_request_media


def _spec(person: dict | None = None) -> dict:
    return {
        "openapi": "3.2.1",
        "components": {
            "schemas": {
                "Person": person
                or {"type": "object", "properties": {"name": {"type": "string"}}},
                "Alias": {"$ref": "#/components/schemas/Person"},
            }
        },
    }


def _document(*, target: str = "Person") -> dict:
    ref = {"$ref": f"#/components/schemas/{target}"}
    return {
        "type": "object",
        "xml": {"name": "record"},
        "properties": {
            "owner": ref,
            "reviewer": ref,
            "team": {"type": "array", "items": ref},
        },
    }


def test_property_and_array_names_belong_to_the_property() -> None:
    spec = _spec()
    result = normalize_xml_schema(spec, _document())
    properties = result["properties"]
    assert properties["owner"]["name"] == "owner"
    assert properties["reviewer"]["name"] == "reviewer"
    assert properties["team"]["items"]["name"] == "team"
    assert (
        normalize_xml_schema(spec, {"$ref": "#/components/schemas/Person"})["name"]
        == "Person"
    )
    assert (
        normalize_xml_schema(spec, {"$ref": "#/components/schemas/Alias"})["name"]
        == "Person"
    )


def test_chains_preserve_property_names_and_xml_name_overrides() -> None:
    spec = _spec({"type": "string", "xml": {"name": "person"}})
    result = normalize_xml_schema(spec, {"$ref": "#/components/schemas/Alias"})
    assert result["name"] == "person"
    one = {
        "type": "object",
        "xml": {"name": "record"},
        "properties": {"owner": {"$ref": "#/components/schemas/Alias"}},
    }
    assert normalize_xml_schema(spec, one)["properties"]["owner"]["name"] == "person"
    with pytest.raises(XmlCodecError, match="Ambiguous XML"):
        normalize_xml_schema(spec, _document(target="Alias"))


@pytest.mark.parametrize(
    "siblings",
    [{"xml": {"name": "altered"}}, {"maxLength": 4}, {"description": "ignored?"}],
)
def test_sibling_constraints_rejected_at_every_reference_hop(siblings: dict) -> None:
    spec = _spec()
    spec["components"]["schemas"]["Alias"].update(siblings)
    for schema in ({"$ref": "#/components/schemas/Alias"}, _document(target="Alias")):
        before = deepcopy(spec)
        with pytest.raises(XmlCodecError, match="no siblings"):
            normalize_xml_schema(spec, schema)
        with pytest.raises(XmlCodecError, match="no siblings"):
            normalize_request_media(
                spec,
                {"required": True, "content": {"application/xml": {"schema": schema}}},
            )
        assert spec == before


@pytest.mark.parametrize("ref", ["Missing", "CycleA"])
def test_missing_and_cyclic_reference_chains_rejected(ref: str) -> None:
    spec = _spec()
    spec["components"]["schemas"].update(
        {
            "CycleA": {"$ref": "#/components/schemas/CycleB"},
            "CycleB": {"$ref": "#/components/schemas/CycleA"},
        }
    )
    with pytest.raises(XmlCodecError):
        normalize_xml_schema(spec, {"$ref": f"#/components/schemas/{ref}"})


def test_escaped_json_pointer_names_preserve_property_name() -> None:
    spec = _spec()
    spec["components"]["schemas"]["Holder"] = {
        "type": "object",
        "properties": {"P/Q~R": {"type": "string", "xml": {"name": "safe"}}},
    }
    for ref in (
        "#/components/schemas/Holder/properties/P~1Q~0R",
        "#/components/schemas/Holder/properties/P%7E1Q%7E0R",
    ):
        assert normalize_xml_schema(spec, {"$ref": ref})["name"] == "safe"
        field = {
            "type": "object",
            "xml": {"name": "root"},
            "properties": {"owner": {"$ref": ref}},
        }
        assert (
            normalize_xml_schema(spec, field)["properties"]["owner"]["name"] == "safe"
        )
    for ref in (
        "#/components/schemas/P~2Q",
        "#/components/schemas/P%ZZ",
        "#/components/schemas/P%FF",
    ):
        with pytest.raises(XmlCodecError, match=r"escape|encoding"):
            normalize_xml_schema(spec, {"$ref": ref})
