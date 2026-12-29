"""Exercise media negotiation and raw binary bytes through generated tools."""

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


class Capture(BaseHTTPRequestHandler):
    requests: ClassVar[list[tuple[str, bytes, str]]] = []

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.requests.append((self.path, body, self.headers.get("Content-Type", "")))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, _format: str, *_args: object) -> None:
        pass


@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_request_media_selection_wire(tmp_path: Path, transport: str) -> None:
    content = {
        "application/json": {"schema": {"type": "string"}},
        "text/plain": {"schema": {"type": ["string"]}},
        "application/octet-stream": {"schema": {}},
        "application/x-www-form-urlencoded": {
            "encoding": {"items": {"contentType": "application/json"}},
            "schema": {
                "type": "object",
                "allOf": [
                    {
                        "type": "object",
                        "properties": {
                            "object": {
                                "type": "object",
                                "properties": {"name": {"type": "string"}},
                            }
                        },
                    },
                    {
                        "type": "object",
                        "properties": {
                            "items": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {"name": {"type": "string"}},
                                },
                            }
                        },
                    },
                ],
            },
        },
        "application/xml": {
            "schema": {
                "type": "object",
                "xml": {"name": "item"},
                "properties": {"value": {"type": "string"}},
            }
        },
    }
    spec = {
        "openapi": "3.2.0",
        "info": {"title": "Media", "version": "1"},
        "paths": {
            "/send": {
                "post": {
                    "operationId": "send",
                    "requestBody": {"required": True, "content": content},
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    out = tmp_path / "generated"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(path), "-d", str(out), "--transport", transport]
    )
    assert result.exit_code == 0, result.output
    _build(out)
    Capture.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def exercise(connection: ConnectionSettings) -> None:
        for media, value in (
            ("application/json", "123"),
            ("text/plain", "hello"),
            ("application/octet-stream", {"base64": "AP8B"}),
            ("application/xml", {"value": "a&b"}),
            (
                "application/x-www-form-urlencoded",
                {"object": {"name": "a&b"}, "items": [{"name": "A B"}, {"name": "C"}]},
            ),
        ):
            result = await execute_mcp_server(
                ServerTestRequest(
                    transport,
                    "call",
                    {
                        "tool_name": "send",
                        "tool_arguments": {
                            "requestBody": {"contentType": media, "value": value},
                        },
                    },
                    connection=connection,
                )
            )
            assert not result.get("result", result).get("isError", False), result
        invalid = await execute_mcp_server(
            ServerTestRequest(
                transport,
                "call",
                {
                    "tool_name": "send",
                    "tool_arguments": {
                        "requestBody": {
                            "contentType": "application/octet-stream",
                            "value": {"base64": "////="},
                        },
                    },
                },
                connection=connection,
            )
        )
        assert invalid.get("result", invalid).get("isError") is True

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
    assert Capture.requests == [
        ("/send", b'"123"', "application/json"),
        ("/send", b"hello", "text/plain"),
        ("/send", b"\x00\xff\x01", "application/octet-stream"),
        ("/send", b"<item><value>a&amp;b</value></item>", "application/xml"),
        (
            "/send",
            b"object=%7B%22name%22%3A%22a%26b%22%7D&items=%7B%22name%22%3A%22A+B%22%7D&items=%7B%22name%22%3A%22C%22%7D",
            "application/x-www-form-urlencoded",
        ),
    ]
