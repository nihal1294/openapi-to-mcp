"""Coverage of the supported XML layout subset."""

import pytest

from openapi_to_mcp.common.xml_codec import XmlCodecError, normalize_xml_schema


def test_normalize_xml_nodes_and_namespaces() -> None:
    schema = {
        "type": "object",
        "xml": {"name": "person"},
        "properties": {
            "id": {"type": "integer", "xml": {"nodeType": "attribute"}},
            "label": {"type": "string", "xml": {"nodeType": "cdata"}},
            "pets": {
                "type": "array",
                "xml": {"nodeType": "element"},
                "items": {
                    "type": "string",
                    "xml": {"name": "pet", "namespace": "urn:pet", "prefix": "p"},
                },
            },
        },
    }
    metadata = normalize_xml_schema({"openapi": "3.2.1"}, schema)
    assert metadata["name"] == "person"
    assert metadata["properties"]["id"]["node"] == "attribute"
    assert metadata["properties"]["label"]["node"] == "cdata"
    assert metadata["properties"]["pets"]["node"] == "element"
    assert metadata["properties"]["pets"]["items"]["namespace"] == "urn:pet"


def test_normalize_reference_and_unwrapped_array() -> None:
    spec = {
        "components": {
            "schemas": {
                "Pet": {
                    "type": "object",
                    "properties": {
                        "tags": {"type": "array", "items": {"type": "string"}}
                    },
                }
            }
        }
    }
    result = normalize_xml_schema(spec, {"$ref": "#/components/schemas/Pet"})
    assert result["name"] == "Pet"
    assert result["properties"]["tags"]["node"] == "none"
    assert result["properties"]["tags"]["items"]["name"] == "tags"


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "object"},
        {"type": ["object", "null"], "xml": {"name": "x"}},
        {
            "type": "object",
            "xml": {"name": "x"},
            "properties": {
                "x": {"type": "string"},
                "y": {"type": "string", "xml": {"name": "x"}},
            },
        },
        {
            "type": "object",
            "xml": {"name": "x"},
            "properties": {
                "x": {"type": "string", "xml": {"nodeType": "text"}},
                "y": {"type": "string", "xml": {"nodeType": "cdata"}},
            },
        },
        {
            "type": "object",
            "xml": {"name": "x"},
            "additionalProperties": {"type": "string"},
        },
        {"type": "string", "xml": {"name": "x", "prefix": "p"}},
        {"type": "array", "xml": {"name": "x"}, "items": {"type": "string"}},
        {"$ref": "https://example.com/schema"},
    ],
)
def test_unsupported_layouts_fail_closed(schema) -> None:
    with pytest.raises(XmlCodecError):
        normalize_xml_schema({}, schema)


def test_conflicting_attribute_prefixes_are_rejected() -> None:
    schema = {
        "type": "object",
        "xml": {"name": "root"},
        "properties": {
            "a": {
                "type": "string",
                "xml": {"nodeType": "attribute", "prefix": "p", "namespace": "urn:a"},
            },
            "b": {
                "type": "string",
                "xml": {"nodeType": "attribute", "prefix": "p", "namespace": "urn:b"},
            },
        },
    }
    with pytest.raises(XmlCodecError):
        normalize_xml_schema({}, schema)


def test_wrapped_array_name_is_inherited_by_unnamed_items() -> None:
    schema = {
        "type": "array",
        "xml": {"name": "aliens", "nodeType": "element"},
        "items": {"type": "string"},
    }
    result = normalize_xml_schema({}, schema)
    assert result["items"]["name"] == "aliens"
