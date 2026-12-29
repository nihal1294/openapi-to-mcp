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


def test_xml_response_projects_constraints_and_refuses_unknown_keywords() -> None:
    from openapi_to_mcp.mapping.response_media import map_response_media  # noqa: PLC0415

    schema = {
        "type": "object",
        "xml": {"name": "item"},
        "required": ["status"],
        "properties": {"status": {"type": "string", "enum": ["ready"]}},
    }
    response = {"schema": schema, "x-mcp-xml": True}
    operation = {"responses": {"200": {"content": {"application/xml": response}}}}
    spec = {"openapi": "3.2.1"}
    entry = map_response_media(operation, spec)[0]
    assert entry["xmlSchema"]["required"] == ["status"]
    assert entry["xmlSchema"]["properties"]["status"]["enum"] == ["ready"]
    schema["properties"]["status"]["unrecognizedAssertion"] = True
    assert "xml" not in map_response_media(operation, spec)[0]


def test_xml_response_projection_keeps_30_writeonly_direction() -> None:
    from openapi_to_mcp.mapping.response_media import map_response_media  # noqa: PLC0415

    schema = {
        "type": "object",
        "xml": {"name": "item"},
        "required": ["secret", "status"],
        "properties": {
            "status": {"type": "string"},
            "secret": {"type": "string", "writeOnly": True},
        },
    }
    operation = {
        "responses": {
            "200": {
                "content": {"application/xml": {"schema": schema, "x-mcp-xml": True}}
            }
        }
    }
    entry = map_response_media(operation, {"openapi": "3.0.4"})[0]
    assert entry["xmlSchema"]["required"] == ["status"]
