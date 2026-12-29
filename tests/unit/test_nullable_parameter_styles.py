"""Nullable schemas retain their non-null parameter shape."""

from typing import Any

import pytest

from openapi_to_mcp.common.exceptions import MappingError
from openapi_to_mcp.mapping.mapper import Mapper
from openapi_to_mcp.mapping.parameters import validate_parameter


@pytest.mark.parametrize("kind", [["array", "null"], ["null", "array"]])
def test_nullable_array_styles(kind: list[str]) -> None:
    schema = {"type": kind, "items": {"type": "string"}}
    validate_parameter(
        {"in": "query", "style": "pipeDelimited", "schema": schema},
        openapi_version="3.1.0",
    )
    with pytest.raises(MappingError, match="Compound form"):
        validate_parameter({"in": "cookie", "schema": schema}, openapi_version="3.1.0")


@pytest.mark.parametrize("kind", [["object", "null"], ["null", "object"]])
def test_nullable_deep_object(kind: list[str]) -> None:
    validate_parameter(
        {
            "in": "query",
            "style": "deepObject",
            "explode": True,
            "schema": {"type": kind},
        },
        openapi_version="3.1.0",
    )


@pytest.mark.parametrize(
    "nested", [["array", "null"], ["null", "object"], ["null", "array", "string"]]
)
def test_nested_compound_types_are_rejected(nested: list[str]) -> None:
    with pytest.raises(MappingError, match="Nested"):
        validate_parameter(
            {
                "in": "query",
                "schema": {
                    "type": "object",
                    "properties": {"nested": {"type": nested}},
                },
            }
        )


@pytest.mark.parametrize(
    "bad_type", [["null", {}], {"bad": "type"}, [["array"], "null"]]
)
def test_malformed_types_do_not_raise_type_error(bad_type: Any) -> None:
    with pytest.raises(MappingError):
        validate_parameter(
            {"in": "query", "style": "pipeDelimited", "schema": {"type": bad_type}}
        )


def test_nullable_local_ref_selects_bracket_profile() -> None:
    spec = {
        "openapi": "3.1.0",
        "components": {
            "schemas": {
                "Array": {"type": ["null", "array"], "items": {"type": "string"}}
            }
        },
        "paths": {
            "/x": {
                "get": {
                    "operationId": "x",
                    "parameters": [
                        {
                            "name": "items",
                            "in": "query",
                            "style": "deepObject",
                            "schema": {"$ref": "#/components/schemas/Array"},
                        }
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    mapped = Mapper(spec, strict=True).map_tools()
    assert (
        mapped[0]["_original_parameters"][0]["serialization_profile"] == "bracket-form"
    )


def test_nullable_nested_local_ref_is_rejected() -> None:
    spec = {
        "openapi": "3.1.0",
        "components": {
            "schemas": {
                "Nested": {"type": ["null", "array"], "items": {"type": "string"}}
            }
        },
        "paths": {
            "/x": {
                "get": {
                    "operationId": "x",
                    "parameters": [
                        {
                            "name": "value",
                            "in": "query",
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "nested": {"$ref": "#/components/schemas/Nested"}
                                },
                            },
                        }
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    with pytest.raises(MappingError, match="Nested"):
        Mapper(spec, strict=True).map_tools()
