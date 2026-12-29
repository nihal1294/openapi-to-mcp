"""Nullable compound parameter schemas keep their declared wire styles."""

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
def test_nullable_parameter_shapes_on_wire(tmp_path: Path, transport: str) -> None:
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Nullable parameters", "version": "1"},
        "components": {
            "schemas": {
                "Array": {"type": ["null", "array"], "items": {"type": "string"}}
            }
        },
        "paths": {
            "/items": {
                "get": {
                    "operationId": "items",
                    "parameters": [
                        {
                            "name": "bracket",
                            "in": "query",
                            "style": "deepObject",
                            "schema": {"$ref": "#/components/schemas/Array"},
                        },
                        {
                            "name": "pipe",
                            "in": "query",
                            "style": "pipeDelimited",
                            "explode": False,
                            "schema": {
                                "type": ["array", "null"],
                                "items": {"type": "string"},
                            },
                        },
                        {
                            "name": "deep",
                            "in": "query",
                            "style": "deepObject",
                            "explode": True,
                            "schema": {
                                "type": ["null", "object"],
                                "properties": {"name": {"type": "string"}},
                            },
                        },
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
        arguments = {
            "bracket": ["a", "b"],
            "pipe": ["x,y", "z"],
            "deep": {"name": "a/b"},
        }
        response = await asyncio.wait_for(
            execute_mcp_server(
                ServerTestRequest(
                    transport,
                    "call",
                    {"tool_name": "items", "tool_arguments": arguments},
                    connection=connection,
                )
            ),
            timeout=30,
        )
        assert not response.get("result", response).get("isError"), response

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
    assert [item[0] for item in Capture.requests] == [
        "/items?bracket[]=a&bracket[]=b&pipe=x%2Cy%7Cz&deep[name]=a%2Fb"
    ]
