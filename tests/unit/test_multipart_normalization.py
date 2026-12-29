"""Multipart request projection and unsupported declarations."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common.multipart import MultipartError, normalize_multipart


def media() -> dict:
    return {
        "schema": {
            "type": "object",
            "properties": {
                "file": {"$ref": "#/components/schemas/File"},
                "files": {
                    "type": "array",
                    "items": {"$ref": "#/components/schemas/File"},
                },
                "note": {"type": "string"},
            },
            "required": ["file"],
        },
        "encoding": {
            "file": {
                "contentType": "image/png",
                "headers": {"X-Part": {"schema": {"type": "string", "const": "photo"}}},
            }
        },
    }


def test_projection_and_metadata() -> None:
    spec = {"components": {"schemas": {"File": {}}}}
    schema, metadata = normalize_multipart(spec, media())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    assert validator.is_valid({"file": {"base64": "AAEC", "filename": "a.png"}})
    assert not validator.is_valid({"file": "AAEC"})
    assert not validator.is_valid({"file": {"base64": "AAEC", "extra": "x"}})
    assert metadata["fields"]["file"] == {
        "kind": "binary",
        "contentType": "image/png",
        "headers": {"X-Part": "photo"},
    }
    assert metadata["fields"]["files"]["item"]["kind"] == "binary"


@pytest.mark.parametrize(
    "change",
    ["positional", "nested", "unsafe_name", "dynamic_header", "extra", "unsafe_type"],
)
def test_reject_unsupported_declarations(change: str) -> None:
    spec = {"components": {"schemas": {"File": {}}}}
    source = media()
    if change == "positional":
        source["prefixEncoding"] = []
    elif change == "nested":
        source["encoding"]["file"]["encoding"] = {}
    elif change == "unsafe_name":
        source["schema"]["properties"]["bad\r\nname"] = {"type": "string"}
    elif change == "dynamic_header":
        source["encoding"]["file"]["headers"]["X-Part"]["schema"].pop("const")
    elif change == "extra":
        source["schema"]["additionalProperties"] = True
    else:
        source["encoding"]["file"]["contentType"] = "image/png\r\nBad: yes"
    with pytest.raises(MultipartError):
        normalize_multipart(spec, source)


def test_versioned_binary_annotations() -> None:
    source = {
        "schema": {
            "type": "object",
            "properties": {
                "data": {"type": "string", "format": "binary"},
            },
        }
    }
    _, legacy = normalize_multipart({"openapi": "3.0.3"}, source)
    _, modern = normalize_multipart({"openapi": "3.2.1"}, source)
    assert legacy["fields"]["data"]["kind"] == "binary"
    assert modern["fields"]["data"]["kind"] == "string"
    source["schema"]["properties"]["data"]["contentEncoding"] = "base64"
    _, encoded = normalize_multipart({"openapi": "3.2.1"}, source)
    assert encoded["fields"]["data"]["kind"] == "encoded"
    assert encoded["fields"]["data"]["headers"]["Content-Transfer-Encoding"] == "base64"


def test_nested_positional_multipart() -> None:
    source = {
        "schema": {
            "type": "object",
            "properties": {
                "bundles": {
                    "type": "array",
                    "items": {
                        "type": "array",
                        "prefixItems": [
                            {"type": "string"},
                            {},
                        ],
                        "items": False,
                    },
                },
            },
        },
        "encoding": {
            "bundles": {
                "contentType": "multipart/mixed",
                "prefixEncoding": [
                    {},
                    {"contentType": "image/png"},
                ],
            }
        },
    }
    schema, result = normalize_multipart({"openapi": "3.2.1"}, source)
    nested = result["fields"]["bundles"]["item"]
    assert nested["kind"] == "nested"
    assert [x["kind"] for x in nested["prefix"]] == ["string", "binary"]
    assert nested["item"] is None
    assert Draft202012Validator(schema).is_valid(
        {"bundles": [["hello", {"base64": "AA=="}]]}
    )


def test_scalar_json_content_type() -> None:
    source = {
        "schema": {"type": "object", "properties": {"label": {"type": "string"}}},
        "encoding": {"label": {"contentType": "application/json"}},
    }
    schema, metadata = normalize_multipart({"openapi": "3.2.1"}, source)
    assert schema["properties"]["label"] == {"type": "string"}
    assert metadata["fields"]["label"]["contentType"] == "application/json"


def test_scalar_form_style_ignores_content_type() -> None:
    source = {
        "schema": {"type": "object", "properties": {"label": {"type": "string"}}},
        "encoding": {
            "label": {
                "style": "form",
                "contentType": "application/json",
                "allowReserved": True,
            }
        },
    }
    _, metadata = normalize_multipart({"openapi": "3.2.1"}, source)
    assert metadata["fields"]["label"]["contentType"] == "text/plain"
    source["encoding"]["label"]["style"] = "spaceDelimited"
    with pytest.raises(MultipartError, match="styled field"):
        normalize_multipart({"openapi": "3.2.1"}, source)


def test_content_type_part_header_is_ignored() -> None:
    source = media()
    source["encoding"]["file"]["headers"]["Content-Type"] = {"schema": False}
    spec = {"components": {"schemas": {"File": {}}}}
    _, metadata = normalize_multipart(spec, source)
    assert metadata["fields"]["file"]["contentType"] == "image/png"
    assert "Content-Type" not in metadata["fields"]["file"]["headers"]


@pytest.mark.parametrize("with_registry", [False, True])
def test_openapi30_multipart_projection_is_converted(with_registry: bool) -> None:  # noqa: FBT001
    from openapi_to_mcp.mapping.request_media import normalize_request_media  # noqa: PLC0415
    from openapi_to_mcp.schema.registry import SchemaRegistry  # noqa: PLC0415

    spec = {"openapi": "3.0.3"}
    document = {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["count", "asset", "serverFile"],
                    "properties": {
                        "count": {
                            "type": "number",
                            "minimum": 1,
                            "exclusiveMinimum": True,
                            "maximum": 5,
                            "exclusiveMaximum": True,
                        },
                        "comment": {"type": "string", "nullable": True},
                        "asset": {"type": "string", "format": "binary"},
                        "serverFile": {
                            "type": "string",
                            "format": "binary",
                            "readOnly": True,
                        },
                    },
                }
            }
        },
    }
    registry = SchemaRegistry(spec) if with_registry else None
    schema, metadata = normalize_request_media(spec, document, registry=registry)
    Draft202012Validator.check_schema(schema)
    assert schema["properties"]["count"]["exclusiveMinimum"] == 1
    assert schema["properties"]["count"]["exclusiveMaximum"] == 5
    assert schema["properties"]["comment"]["type"] == ["string", "null"]
    assert "serverFile" not in schema["required"]
    assert schema["properties"]["asset"]["required"] == ["base64"]
    assert (
        metadata["fields"] if "fields" in metadata else metadata["multipart"]["fields"]
    )
    validate = Draft202012Validator(schema)
    assert validate.is_valid({"count": 2, "asset": {"base64": "AA=="}})
    assert not validate.is_valid({"count": 1, "asset": {"base64": "AA=="}})
    assert not validate.is_valid({"count": 5, "asset": {"base64": "AA=="}})
    assert not validate.is_valid({"count": 2, "asset": "AA=="})
