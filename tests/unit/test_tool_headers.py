"""Explicit MCP routing header declarations must be safe and reachable."""

import json
from copy import deepcopy

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from openapi_to_mcp.common.exceptions import MappingError
from openapi_to_mcp.diff import DiffAnalyzer
from openapi_to_mcp.mapping.mapper import Mapper
from openapi_to_mcp.mapping.tool_headers import apply_tool_headers


def _schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "region": {"type": "string"},
            "body": {
                "type": "object",
                "properties": {
                    "count": {"type": "integer", "minimum": 0, "maximum": 100}
                },
            },
        },
    }


def test_approved_headers_support_nested_properties_without_narrowing() -> None:
    schema = _schema()
    apply_tool_headers(schema, {"region": "Region", "/body/count": "Count"}, [], {})
    assert schema["properties"]["region"]["x-mcp-header"] == "Region"
    assert (
        schema["properties"]["body"]["properties"]["count"]["x-mcp-header"] == "Count"
    )
    assert schema["properties"]["body"]["properties"]["count"]["maximum"] == 100


@pytest.mark.parametrize(
    "mapping",
    [
        {"region": ""},
        {"region": "Bad Header"},
        {"region": "bad\r\n"},
        {"region": "Region", "/body/count": "region"},
        {"region": "Region", "/region": "Other"},
        {"region": "Authorization"},
        {"missing": "Allowed"},
        {"/body/~2": "Bad"},
    ],
)
def test_invalid_mapping_is_rejected_atomically(mapping: dict) -> None:
    schema = _schema()
    old = deepcopy(schema)
    with pytest.raises(MappingError, match="Invalid or unsafe"):
        apply_tool_headers(schema, mapping, [], {})
    assert schema == old


@pytest.mark.parametrize(
    "child",
    [
        {"type": "number"},
        {"type": "integer"},
        {"type": "integer", "minimum": -(2**53), "maximum": 2},
        {"type": "string", "format": "password"},
        {"type": "string", "writeOnly": True},
        {"$ref": "#/defs/Foo"},
        {"type": ["string", "null"]},
        {"type": "string", "allOf": [{}]},
    ],
)
def test_unrepresentable_or_unsafe_schema_is_rejected(child: dict) -> None:
    with pytest.raises(MappingError):
        apply_tool_headers(
            {"type": "object", "properties": {"region": child}},
            {"region": "Region"},
            [],
            {},
        )


def test_credential_scheme_name_is_blocked_even_if_innocuous() -> None:
    schema = {"type": "object", "properties": {"client": {"type": "string"}}}
    with pytest.raises(MappingError):
        apply_tool_headers(
            schema,
            {"client": "Route"},
            [],
            {"key": {"type": "apiKey", "name": "client"}},
        )


def test_mapper_requires_explicit_opt_in() -> None:
    operation = {
        "operationId": "items",
        "parameters": [{"in": "query", "name": "region", "schema": {"type": "string"}}],
        "responses": {"200": {"description": "ok"}},
    }
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "t", "version": "1"},
        "paths": {"/items": {"get": operation}},
    }
    assert (
        "x-mcp-header"
        not in Mapper(spec=spec).map_tools()[0]["inputSchema"]["properties"]["region"]
    )
    operation["x-mcp-headers"] = {"region": "Region"}
    assert (
        Mapper(spec=spec).map_tools()[0]["inputSchema"]["properties"]["region"][
            "x-mcp-header"
        ]
        == "Region"
    )


def test_preview_and_diff_show_the_selected_schema_annotation(tmp_path) -> None:
    operation = {
        "operationId": "items",
        "parameters": [{"in": "query", "name": "region", "schema": {"type": "string"}}],
        "responses": {"200": {"description": "ok"}},
    }
    before = {
        "openapi": "3.1.0",
        "info": {"title": "t", "version": "1"},
        "paths": {"/items": {"get": operation}},
    }
    after = deepcopy(before)
    after["paths"]["/items"]["get"]["x-mcp-headers"] = {"region": "Region"}
    source = tmp_path / "schema.json"
    source.write_text(json.dumps(after), encoding="utf-8")
    result = CliRunner().invoke(cli, ["preview", "-o", str(source), "--format", "json"])
    assert result.exit_code == 0, result.output
    tools = json.loads(result.output)["tools"]
    assert tools[0]["inputSchema"]["properties"]["region"]["x-mcp-header"] == "Region"
    report = DiffAnalyzer(before, after).analyze("before", "after")
    assert "input_schema_changed" in [change.code for change in report.changes]
