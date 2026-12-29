"""Generated tools enforce object input constraints on each transport."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from openapi_to_mcp.adapters.testing import (
    ConnectionSettings,
    ServerTestRequest,
    execute_mcp_server,
)
from openapi_to_mcp.cli import cli
from tests.integration.http_health_support import running_server
from tests.integration.test_form_media_wire import Capture
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_object_constraints_wire(tmp_path: Path, transport: str) -> None:
    schema = {
        "type": "object",
        "minProperties": 1,
        "properties": {"count": {"$ref": "#/components/schemas/Count", "minimum": 0}},
        "maxProperties": 2,
        "patternProperties": {"^x-": {"type": "string"}},
        "additionalProperties": False,
        "dependentRequired": {"x-a": ["x-b"]},
        "dependentSchemas": {"x-a": {"properties": {"x-b": {"const": "paired"}}}},
    }
    spec = {
        "openapi": "3.2.1",
        "info": {"title": "Object constraints", "version": "1"},
        "components": {"schemas": {"Count": {"type": "integer", "minimum": 5}}},
        "paths": {
            "/items": {
                "get": {
                    "operationId": "items",
                    "parameters": [
                        {
                            "name": "whole",
                            "in": "querystring",
                            "required": True,
                            "content": {"application/json": {"schema": schema}},
                        }
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    out = tmp_path / "generated"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(source), "-d", str(out), "--transport", transport]
    )
    assert result.exit_code == 0, result.output
    _build(out)
    Capture.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def exercise(connection: ConnectionSettings) -> None:
        listed = await execute_mcp_server(
            ServerTestRequest(transport, "list", connection=connection)
        )
        field = listed.get("result", listed)["tools"][0]["inputSchema"]["properties"][
            "whole"
        ]
        assert field["additionalProperties"] is False
        assert field["patternProperties"]["^x-"]["type"] == "string"
        assert field["dependentRequired"] == schema["dependentRequired"]
        assert field["dependentSchemas"] == schema["dependentSchemas"]
        for value, invalid in (
            ({"x-z": "ok"}, False),
            ({"count": 5}, False),
            ({"count": 1}, True),
            ({"x-a": "ok", "x-b": "paired"}, False),
            ({"x-a": "ok"}, True),
            ({"x-a": "ok", "x-b": "wrong"}, True),
            ({}, True),
            ({"bad": "x"}, True),
            ({"x-z": 1}, True),
            ({"x-a": "a", "x-b": "paired", "x-c": "c"}, True),
        ):
            response = await execute_mcp_server(
                ServerTestRequest(
                    transport,
                    "call",
                    {"tool_name": "items", "tool_arguments": {"whole": value}},
                    connection=connection,
                )
            )
            response = response.get("result", response)
            assert bool(response.get("isError")) == invalid, response

    try:
        env = {"TARGET_API_BASE_URL": f"http://127.0.0.1:{server.server_port}"}
        if transport == "stdio":
            asyncio.run(
                exercise(
                    ConnectionSettings(
                        server_cmd=f"node {out / 'build' / 'index.js'}", env=env
                    )
                )
            )
        else:
            with running_server(out, **env) as (url, _):
                asyncio.run(exercise(ConnectionSettings(endpoint_url=url + "/mcp")))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert len(Capture.requests) == 3
