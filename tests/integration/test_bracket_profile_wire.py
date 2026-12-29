"""Bracket-form compatibility is selected by declarations, not provider names."""

import asyncio
import json
import threading
from http.server import ThreadingHTTPServer
from typing import TYPE_CHECKING

from click.testing import CliRunner

from openapi_to_mcp.adapters.testing import (
    ConnectionSettings,
    ServerTestRequest,
    execute_mcp_server,
)
from openapi_to_mcp.cli import cli
from tests.integration.test_form_media_wire import Capture
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path


def test_bracket_form_does_not_change_other_parameter_modes(tmp_path: Path) -> None:
    parameters = [
        {
            "name": "arr",
            "in": "query",
            "style": "deepObject",
            "schema": {"type": "array", "items": {"type": "string"}},
        },
        {"name": "plain", "in": "query", "schema": {"type": "string"}},
        {
            "name": "pipe",
            "in": "query",
            "style": "pipeDelimited",
            "explode": False,
            "schema": {"type": "array", "items": {"type": "string"}},
        },
        {
            "name": "reserved",
            "in": "query",
            "allowReserved": True,
            "schema": {"type": "string"},
        },
        {
            "name": "json",
            "in": "query",
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {"x": {"type": "string"}},
                    }
                }
            },
        },
    ]
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Mixed", "version": "1"},
        "paths": {
            "/test": {
                "get": {
                    "operationId": "test",
                    "parameters": parameters,
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    output = tmp_path / "generated"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(source), "-d", str(output), "--transport", "stdio"]
    )
    assert result.exit_code == 0, result.output
    _build(output)
    Capture.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = ConnectionSettings(
            server_cmd=f"node {output / 'build' / 'index.js'}",
            env={"TARGET_API_BASE_URL": f"http://127.0.0.1:{server.server_port}"},
        )
        arguments = {
            "arr": ["a/b", "c"],
            "plain": "hi there",
            "pipe": ["a,b", "c"],
            "reserved": "a/b",
            "json": {"x": "a,b"},
        }
        response = asyncio.run(
            asyncio.wait_for(
                execute_mcp_server(
                    ServerTestRequest(
                        "stdio",
                        "call",
                        {"tool_name": "test", "tool_arguments": arguments},
                        connection=connection,
                    )
                ),
                timeout=30,
            )
        )
        assert not response.get("result", response).get("isError"), response
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert [request[0] for request in Capture.requests] == [
        "/test?arr[]=a%2Fb&arr[]=c&plain=hi+there&pipe=a%2Cb%7Cc&reserved=a/b&json=%7B%22x%22%3A%22a%2Cb%22%7D"
    ]
