"""Multipart schemas must match the supported part serialization."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.common.multipart import MultipartError, normalize_multipart
from openapi_to_mcp.mapping.request_media import normalize_request_media
from openapi_to_mcp.schema.registry import SchemaRegistry


@pytest.mark.parametrize("version", ["3.0.3", "3.1.0", "3.2.1"])
@pytest.mark.parametrize("at_root", [True, False])
def test_root_reference_siblings_never_drop_constraints(
    version: str,
    at_root: bool,  # noqa: FBT001
) -> None:
    spec = {
        "openapi": version,
        "components": {
            "schemas": {
                "A": {"$ref": "#/components/schemas/B"},
                "B": {"type": "object", "properties": {"x": {"type": "string"}}},
            }
        },
    }
    root = {"$ref": "#/components/schemas/A"}
    (root if at_root else spec["components"]["schemas"]["A"])["required"] = ["x"]
    with pytest.raises(MultipartError, match="reference"):
        normalize_multipart(spec, {"schema": root})


@pytest.mark.parametrize("version", ["3.1.0", "3.2.1"])
def test_positional_constraint_rejected_on_repeated_array(version: str) -> None:
    spec = {"openapi": version}
    array = {
        "type": "array",
        "prefixItems": [{"type": "integer"}],
        "items": {"type": "string"},
    }
    for schema in (array, {"$ref": "#/components/schemas/Array"}):
        spec["components"] = {"schemas": {"Array": array}}
        with pytest.raises(MultipartError, match="positional"):
            normalize_multipart(
                spec, {"schema": {"type": "object", "properties": {"a": schema}}}
            )


@pytest.mark.parametrize("version", ["3.0.3", "3.1.0", "3.2.1"])
def test_nullable_json_fields_accept_null_and_other_encodings_reject(
    version: str,
) -> None:
    field = (
        {"type": "string", "nullable": True}
        if version.startswith("3.0")
        else {"type": ["string", "null"]}
    )
    spec = {"openapi": version, "components": {"schemas": {"Field": field}}}
    media = {
        "schema": {
            "type": "object",
            "properties": {
                "x": {"$ref": "#/components/schemas/Field"},
                "list": {
                    "type": "array",
                    "items": {"$ref": "#/components/schemas/Field"},
                },
            },
        },
        "encoding": {
            "x": {"contentType": "application/json"},
            "list": {"contentType": "application/json"},
        },
    }
    body = {"content": {"multipart/form-data": media}}
    schema, metadata = normalize_request_media(
        spec, body, registry=SchemaRegistry(spec)
    )
    assert Draft202012Validator(schema).is_valid({"x": None, "list": [None, "hello"]})
    assert metadata["multipart"]["fields"]["x"]["nullable"]
    assert metadata["multipart"]["fields"]["list"]["item"]["nullable"]
    del media["encoding"]["x"]
    with pytest.raises(MultipartError, match=r"Nullable.*JSON"):
        normalize_multipart(spec, media)


def test_root_assertions_and_nullable_array_fail_explicitly() -> None:
    for extra in ({"not": {"required": ["x"]}}, {"nullable": True}):
        with pytest.raises(MultipartError):
            normalize_multipart(
                {"openapi": "3.0.3"}, {"schema": {"type": "object", **extra}}
            )
    with pytest.raises(MultipartError, match="cannot be nullable"):
        normalize_multipart(
            {"openapi": "3.2.1"},
            {
                "schema": {
                    "type": "object",
                    "properties": {
                        "values": {
                            "type": ["array", "null"],
                            "items": {"type": "string"},
                        }
                    },
                }
            },
        )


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
    document["content"]["multipart/form-data"]["encoding"] = {
        "comment": {"contentType": "application/json"}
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


@pytest.mark.parametrize("version", ["3.0.3", "3.1.0", "3.2.1"])
def test_field_reference_chain_siblings_are_rejected(version: str) -> None:
    spec = {
        "openapi": version,
        "components": {
            "schemas": {
                "A": {"$ref": "#/components/schemas/B", "maxLength": 2},
                "B": {"type": "string"},
            }
        },
    }
    media = {
        "schema": {
            "type": "object",
            "properties": {"value": {"$ref": "#/components/schemas/A"}},
        }
    }
    with pytest.raises(MultipartError, match="reference"):
        normalize_multipart(spec, media)


def test_invalid_openapi30_nullable_flag_is_rejected() -> None:
    schema = {
        "type": "object",
        "properties": {"x": {"type": "string", "nullable": "true"}},
    }
    with pytest.raises(MultipartError, match="nullable flag"):
        normalize_multipart({"openapi": "3.0.3"}, {"schema": schema})
