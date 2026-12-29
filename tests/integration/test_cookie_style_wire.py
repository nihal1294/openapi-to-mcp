"""OpenAPI cookie style preserves ordered raw Cookie header values."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, ClassVar

import pytest
from click.testing import CliRunner

from openapi_to_mcp.adapters.testing import (
    ConnectionSettings,
    ServerTestRequest,
    execute_mcp_server,
)
from openapi_to_mcp.cli import cli
from tests.integration.http_health_support import running_server
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path


class CookieCapture(BaseHTTPRequestHandler):
    headers_seen: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        self.headers_seen.append(self.headers.get("Cookie", ""))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, _format: str, *_args: object) -> None:
        pass


@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_cookie_style_wire(tmp_path: Path, transport: str) -> None:
    parameters = [
        {
            "in": "cookie",
            "name": "color",
            "style": "cookie",
            "schema": {"type": "array", "items": {"type": "string"}},
        },
        {
            "in": "cookie",
            "name": "settings",
            "style": "cookie",
            "schema": {"type": "object", "additionalProperties": {"type": "string"}},
        },
    ]
    spec = {
        "openapi": "3.2.1",
        "info": {"title": "Cookie", "version": "1"},
        "paths": {
            "/items": {
                "get": {
                    "operationId": "items",
                    "parameters": parameters,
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
    CookieCapture.headers_seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), CookieCapture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def exercise(connection: ConnectionSettings) -> None:
        args = {"color": ["blue", "red"], "settings": {"greeting": "hello%2Cworld!"}}
        response = await execute_mcp_server(
            ServerTestRequest(
                transport,
                "call",
                {"tool_name": "items", "tool_arguments": args},
                connection=connection,
            )
        )
        assert not response.get("result", response).get("isError"), response
        args["color"] = ["bad; injected=value"]
        response = await execute_mcp_server(
            ServerTestRequest(
                transport,
                "call",
                {"tool_name": "items", "tool_arguments": args},
                connection=connection,
            )
        )
        assert response.get("result", response).get("isError"), response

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
    assert CookieCapture.headers_seen == [
        "color=blue; color=red; greeting=hello%2Cworld!"
    ]
