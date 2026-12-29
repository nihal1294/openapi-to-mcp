"""Parameter support and server precedence fail safely."""

import pytest

from openapi_to_mcp.common.exceptions import MappingError
from openapi_to_mcp.mapping.parameters import (
    apply_bracket_form_profile,
    validate_parameter,
)
from openapi_to_mcp.mapping.servers import select_server


def test_server_precedence_and_resolution() -> None:
    spec = {"servers": [{"url": "https://root.example/v1"}]}
    path = {
        "servers": [
            {"url": "/path/{version}", "variables": {"version": {"default": "v2"}}}
        ]
    }
    operation = {"servers": [{"url": "../op"}]}
    assert select_server(
        spec, path, operation, document_url="https://host.example/api/spec.json"
    ) == {"url": "https://host.example/op"}
    assert select_server(spec, path, {}) == {"url": "/path/v2"}
    assert select_server(spec, {}, {}) == {"url": "https://root.example/v1"}
    assert select_server(spec, path, {"servers": []}) is None


@pytest.mark.parametrize(
    "url",
    [
        "//evil.example",
        "https://user:pass@example.com",
        "https://host.example/?token=x",
        "file:///etc",
        "https://host.example/#x",
    ],
)
def test_server_rejects_unsafe_url(url: str) -> None:
    with pytest.raises(MappingError):
        select_server({"servers": [{"url": url}]}, {}, {})


def test_server_rejects_unsafe_variable() -> None:
    server = {
        "url": "https://{host}.example",
        "variables": {"host": {"default": "host@evil"}},
    }
    with pytest.raises(MappingError):
        select_server({"servers": [server]}, {}, {})


@pytest.mark.parametrize(
    "parameter",
    [
        {"in": "query", "style": "matrix"},
        {"in": "path", "style": "form"},
        {"in": "query", "style": "deepObject", "explode": False},
        {"in": "query", "style": "pipeDelimited", "explode": True},
        {"in": "cookie", "schema": {"type": "array"}},
        {"in": "query", "content": {"application/xml": {}}},
        {"in": "query", "schema": {}, "content": {"application/json": {}}},
    ],
)
def test_unsupported_parameters_fail(parameter: dict) -> None:
    with pytest.raises(MappingError):
        validate_parameter(parameter)


def test_supported_parameters() -> None:
    for parameter in (
        {"in": "path", "style": "label"},
        {
            "in": "query",
            "style": "deepObject",
            "explode": True,
            "schema": {"type": "object"},
        },
        {"in": "query", "content": {"application/json": {}}},
    ):
        validate_parameter(parameter)


def test_nested_parameter_shape_is_rejected() -> None:
    parameter = {
        "in": "query",
        "schema": {
            "type": "object",
            "properties": {"nested": {"type": "array", "items": {"type": "string"}}},
        },
    }
    with pytest.raises(MappingError, match="Nested"):
        validate_parameter(parameter)


def test_cookie_style_is_32_only() -> None:
    parameter = {"in": "cookie", "style": "cookie", "schema": {"type": "string"}}
    for version in ("3.0.3", "3.1.0"):
        with pytest.raises(MappingError, match=r"3\.2"):
            validate_parameter(parameter, openapi_version=version)
    validate_parameter(parameter, openapi_version="3.2.1")


def test_deep_object_explode_is_ignored_in_32() -> None:
    parameter = {
        "in": "query",
        "style": "deepObject",
        "explode": False,
        "schema": {"type": "object"},
    }
    with pytest.raises(MappingError):
        validate_parameter(parameter, openapi_version="3.1.0")
    validate_parameter(parameter, openapi_version="3.2.1")


def test_bracket_profile_is_narrow_and_retains_other_styles() -> None:
    params = [
        {
            "in": "query",
            "style": "deepObject",
            "explode": None,
            "_schema_type": "array",
        },
        {"in": "query", "style": "form", "_schema_type": "string"},
        {"in": "query", "style": "form", "allow_reserved": True},
        {"in": "query", "style": "pipeDelimited"},
        {"in": "query", "content_type": "application/json"},
    ]
    apply_bracket_form_profile(params)
    assert [p.get("serialization_profile") for p in params] == [
        "bracket-form",
        "bracket-form",
        None,
        None,
        None,
    ]
    assert all("_schema_type" not in p for p in params)


def test_bracket_profile_requires_deep_object_array() -> None:
    for param in (
        {
            "in": "query",
            "style": "deepObject",
            "explode": None,
            "_schema_type": "object",
        },
        {
            "in": "query",
            "style": "deepObject",
            "explode": True,
            "_schema_type": "array",
        },
        {"in": "query", "style": "form", "explode": None, "_schema_type": "array"},
    ):
        apply_bracket_form_profile([param])
        assert "serialization_profile" not in param
