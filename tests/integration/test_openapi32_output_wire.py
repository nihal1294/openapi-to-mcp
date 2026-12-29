"""Exercise OpenAPI 3.2 output schemas through generated MCP transports."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from jsonschema import Draft202012Validator

from tests.integration import test_output_schema_transports as wire

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _spec() -> dict:
    def response(schema: dict) -> dict:
        return {
            "description": "success",
            "content": {"application/json": {"schema": schema}},
        }

    def operation(responses: dict) -> dict:
        return {"get": {"operationId": "unused", "responses": responses}}

    first = {"$ref": "#/components/schemas/First"}
    second = {"$ref": "#/components/responses/Second"}
    paths = {
        "/single": operation({"200": response(first)}),
        "/union": operation({"200": response(first), "201": second}),
        "/mixed": operation({"200": response(first), "204": {"description": "empty"}}),
        "/scalar": operation({"200": response({"type": "string"})}),
    }
    for path, item in paths.items():
        item["get"]["operationId"] = path[1:]
    return {
        "openapi": "3.2.1",
        "info": {"title": "Output wire", "version": "1"},
        "paths": paths,
        "components": {
            "schemas": {
                "First": {
                    "type": "object",
                    "properties": {"a": {"type": "string"}},
                    "required": ["a"],
                },
                "Second": {
                    "type": "object",
                    "properties": {"b": {"type": "integer"}},
                    "required": ["b"],
                },
            },
            "responses": {"Second": response({"$ref": "#/components/schemas/Second"})},
        },
    }


class Upstream(wire.Upstream):
    status = 200

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(self.status)
        self.send_header("Content-Type", "Application/JSON; charset=utf-8")
        self.end_headers()
        if self.status != 204:
            if self.path == "/scalar":
                self.wfile.write(b'"hello"')
            else:
                self.wfile.write(b'{"a":"ok"}' if self.status == 200 else b'{"b":7}')


def _exercise(rpc: Callable[[str, dict], dict]) -> None:
    tools = {tool["name"]: tool for tool in rpc("tools/list", {})["tools"]}
    assert "outputSchema" not in tools["mixed"]
    assert "outputSchema" not in tools["scalar"]
    single = Draft202012Validator(tools["single"]["outputSchema"])
    union_schema = tools["union"]["outputSchema"]
    assert len(union_schema["anyOf"]) == 2
    union = Draft202012Validator(union_schema)
    Upstream.status = 200
    result = rpc("tools/call", {"name": "single", "arguments": {}})
    assert not result.get("isError", False)
    assert result["structuredContent"] == {"a": "ok"}
    single.validate(result["structuredContent"])
    assert not single.is_valid({"a": 42})
    for status, expected in ((200, {"a": "ok"}), (201, {"b": 7})):
        Upstream.status = status
        result = rpc("tools/call", {"name": "union", "arguments": {}})
        assert not result.get("isError", False)
        assert result["structuredContent"] == expected
        union.validate(result["structuredContent"])
    assert not union.is_valid({"a": 42, "b": "wrong"})
    for status in (200, 204):
        Upstream.status = status
        result = rpc("tools/call", {"name": "mixed", "arguments": {}})
        assert not result.get("isError", False)
        if status == 204:
            assert "structuredContent" not in result
        else:
            assert json.loads(result["content"][0]["text"]) == {"a": "ok"}
    Upstream.status = 200
    result = rpc("tools/call", {"name": "scalar", "arguments": {}})
    assert not result.get("isError", False)
    assert result["content"][0]["text"] == "hello"
    assert "structuredContent" not in result


@pytest.fixture(params=["stdio", "streamable-http"])
def project(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, str]:
    return wire.build_transport(request.param, tmp_path_factory, _spec())


def test_openapi32_output_schema_on_wire(project: tuple[Path, str]) -> None:
    wire.exercise_transport(project, Upstream, _exercise)
