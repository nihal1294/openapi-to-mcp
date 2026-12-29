"""Modern HTTP enforces opt-in mirrored tool headers before dispatch."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests
from click.testing import CliRunner

from openapi_to_mcp.adapters.testing import (
    ConnectionSettings,
    ServerTestRequest,
    execute_mcp_server,
)
from openapi_to_mcp.cli import cli
from tests.integration.http_health_support import running_server
from tests.integration.test_modern_protocol import message
from tests.integration.test_query_serialization import _build


class Upstream(BaseHTTPRequestHandler):
    calls = 0

    def do_GET(self) -> None:
        type(self).calls += 1
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args) -> None:
        pass


def test_mirrored_headers_on_modern_http(tmp_path) -> None:
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Headers", "version": "1"},
        "paths": {
            "/items": {
                "get": {
                    "operationId": "items",
                    "x-mcp-headers": {"region": "Region", "count": "Count"},
                    "parameters": [
                        {"in": "query", "name": "region", "schema": {"type": "string"}},
                        {
                            "in": "query",
                            "name": "count",
                            "schema": {"type": "integer", "minimum": 0, "maximum": 100},
                        },
                    ],
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }
    source = tmp_path / "api.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    out = tmp_path / "server"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(source), "-d", str(out), "-t", "streamable-http"]
    )
    assert result.exit_code == 0, result.output
    _build(out)
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    worker = threading.Thread(target=upstream.serve_forever, daemon=True)
    worker.start()
    Upstream.calls = 0
    try:
        with running_server(
            out, TARGET_API_BASE_URL=f"http://127.0.0.1:{upstream.server_port}"
        ) as (base, _):

            def send(args, extra):
                body = message("tools/call", {"name": "items", "arguments": args})
                return requests.post(
                    base + "/mcp",
                    json=body,
                    headers={
                        "MCP-Protocol-Version": "2026-07-28",
                        "Mcp-Method": "tools/call",
                        "Mcp-Name": "items",
                        "Accept": "application/json, text/event-stream",
                        **extra,
                    },
                    timeout=10,
                )

            body = message("tools/list")
            listed = requests.post(
                base + "/mcp",
                json=body,
                headers={
                    "MCP-Protocol-Version": "2026-07-28",
                    "Mcp-Method": "tools/list",
                    "Accept": "application/json, text/event-stream",
                },
                timeout=10,
            ).json()
            props = listed["result"]["tools"][0]["inputSchema"]["properties"]
            assert props["region"]["x-mcp-header"] == "Region"
            assert props["count"]["x-mcp-header"] == "Count"
            for args, headers in [
                ({"region": "sensitive-value"}, {}),
                ({"region": "sensitive-value"}, {"Mcp-Param-Region": "different"}),
                ({"region": "sensitive-value"}, {"Mcp-Param-Region": "=?base64?!!!?="}),
                ({"count": 4}, {"Mcp-Param-Count": "5"}),
            ]:
                response = send(args, headers)
                assert response.status_code == 400
                assert response.json()["error"]["code"] == -32020
                assert "sensitive-value" not in response.text
            assert Upstream.calls == 0
            assert (
                send(
                    {"region": "hello", "count": 4},
                    {"Mcp-Param-Region": "hello", "Mcp-Param-Count": "4.0"},
                ).status_code
                == 200
            )
            assert (
                send(
                    {"region": "hé"}, {"Mcp-Param-Region": "=?base64?aMOp?="}
                ).status_code
                == 200
            )
            assert send({}, {}).status_code == 200
            assert Upstream.calls == 3
            legacy = asyncio.run(
                execute_mcp_server(
                    ServerTestRequest(
                        "streamable-http",
                        "call",
                        {"tool_name": "items", "tool_arguments": {"region": "legacy"}},
                        connection=ConnectionSettings(endpoint_url=base + "/mcp"),
                    )
                )
            )
            assert not legacy.get("result", legacy).get("isError", False)
            assert Upstream.calls == 4
        with running_server(
            out,
            TARGET_API_BASE_URL=f"http://127.0.0.1:{upstream.server_port}",
            MCP_TOOL_ACCESS_MODE="allowlist",
            MCP_TOOL_ACCESS_DEFAULT="deny",
        ) as (base, _):
            body = message(
                "tools/call", {"name": "items", "arguments": {"region": "private"}}
            )
            headers = {
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "items",
                "Accept": "application/json, text/event-stream",
            }
            missing = requests.post(
                base + "/mcp", json=body, headers=headers, timeout=10
            )
            mismatch = requests.post(
                base + "/mcp",
                json=body,
                headers={**headers, "Mcp-Param-Region": "different"},
                timeout=10,
            )
            assert (
                missing.json()["result"]["_meta"]["error"]["code"] == "tool_not_allowed"
            )
            assert (
                mismatch.json()["result"]["_meta"]["error"]["code"]
                == "tool_not_allowed"
            )
            assert "Region" not in missing.text
            assert "private" not in missing.text
            assert Upstream.calls == 4
    finally:
        upstream.shutdown()
        upstream.server_close()
        worker.join(timeout=5)
        assert not worker.is_alive()
