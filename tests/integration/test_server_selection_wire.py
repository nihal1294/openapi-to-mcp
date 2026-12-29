"""Server origins require opt-in and explicit base URLs take precedence."""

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
def test_server_allowlist_and_override(tmp_path: Path, transport: str) -> None:
    Capture.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        origin = f"http://127.0.0.1:{server.server_port}"
        spec = {
            "openapi": "3.1.0",
            "info": {"title": "Servers", "version": "1"},
            "servers": [{"url": origin + "/root"}],
            "paths": {
                "/allowed": {
                    "get": {
                        "operationId": "allowed",
                        "responses": {"200": {"description": "OK"}},
                    }
                },
                "/denied": {
                    "servers": [
                        {"url": f"http://localhost:{server.server_port}/elsewhere"}
                    ],
                    "get": {
                        "operationId": "denied",
                        "responses": {"200": {"description": "OK"}},
                    },
                },
            },
        }
        source = tmp_path / "spec.json"
        source.write_text(json.dumps(spec), encoding="utf-8")
        out = tmp_path / "generated"
        result = CliRunner().invoke(
            cli,
            ["generate", "-o", str(source), "-d", str(out), "--transport", transport],
        )
        assert result.exit_code == 0, result.output
        _build(out)

        async def exercise(connection: ConnectionSettings, *, override: bool) -> None:
            for name in ("allowed", "denied"):
                response = await execute_mcp_server(
                    ServerTestRequest(
                        transport,
                        "call",
                        {"tool_name": name, "tool_arguments": {}},
                        connection=connection,
                    )
                )
                response = response.get("result", response)
                assert bool(response.get("isError")) == (
                    name == "denied" and not override
                ), response

        for override in (False, True):
            env = {"MCP_ALLOWED_SERVER_ORIGINS": origin, "TARGET_API_BASE_URL": ""}
            if override:
                env["TARGET_API_BASE_URL"] = origin + "/override"
            if transport == "stdio":
                asyncio.run(
                    exercise(
                        ConnectionSettings(
                            server_cmd=f"node {out / 'build' / 'index.js'}", env=env
                        ),
                        override=override,
                    )
                )
            else:
                with running_server(out, **env) as (url, _):
                    asyncio.run(
                        exercise(
                            ConnectionSettings(endpoint_url=url + "/mcp"),
                            override=override,
                        )
                    )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert [request[0] for request in Capture.requests] == [
        "/root/allowed",
        "/override/allowed",
        "/override/denied",
    ]
