"""Modern JSON values and codec-specific limits on both MCP transports."""

from __future__ import annotations

import json
import os
import select
import subprocess
import threading
from http.server import ThreadingHTTPServer
from typing import TYPE_CHECKING

import pytest
import requests

from tests.integration import test_output_schema_transports as wire
from tests.integration import test_response_media_wire as media
from tests.integration.http_health_support import running_server
from tests.integration.test_modern_protocol import message

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _document() -> dict:
    spec = media._spec()
    for name in ("json", "invalid", "object", "mixed"):
        schema = (
            {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
            }
            if name == "object"
            else {}
        )
        content = {"application/json": {"schema": schema}}
        if name == "mixed":
            content["image/png"] = {"schema": {"type": "string"}}
        spec["paths"][f"/{name}"] = {
            "get": {
                "operationId": name,
                "responses": {"200": {"description": "OK", "content": content}},
            }
        }
    return spec


class Upstream(media.Upstream):
    payload = b"null"

    def do_GET(self) -> None:  # noqa: N802
        if self.path not in {"/json", "/invalid", "/object", "/mixed"}:
            super().do_GET()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.payload)


def _verify(send: Callable[[dict], dict]) -> None:
    index = 0

    def call(name: str) -> dict:
        nonlocal index
        index += 1
        request = message("tools/call", {"name": name, "arguments": {}}, index)
        response = send(request)
        assert "result" in response, response
        return response["result"]

    for payload in (None, True, 0, "hello", [1, "two"], {"ok": False}):
        Upstream.payload = json.dumps(payload).encode()
        result = call("json")
        assert result["structuredContent"] == payload
        assert json.loads(result["content"][0]["text"]) == payload
    for payload in ([], {"ok": "not a boolean"}):
        Upstream.payload = json.dumps(payload).encode()
        rejected = call("object")
        assert rejected["isError"]
        assert "structuredContent" not in rejected
    Upstream.payload = b"invalid"
    assert call("invalid")["isError"]
    assert call("events")["structuredContent"] == [
        {"data": {"id": 1}, "event": "update", "id": "1"}
    ]
    assert call("sequence")["structuredContent"] == [{"id": 1}]
    assert call("stream")["structuredContent"] == [{"id": 1}, {"id": 2}]


def _stdio(out: Path, env: dict[str, str]) -> None:
    with subprocess.Popen(
        ["node", "build/index.js"],  # noqa: S607
        cwd=out,
        env={**os.environ, **env},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as server:
        try:

            def send(body: dict) -> dict:
                assert server.stdin
                assert server.stdout
                server.stdin.write(json.dumps(body) + "\n")
                server.stdin.flush()
                assert select.select([server.stdout], [], [], 10)[0]
                return json.loads(server.stdout.readline())

            _verify(send)
        finally:
            server.terminate()
            server.wait(timeout=8)


def _http(out: Path, env: dict[str, str]) -> None:
    with running_server(out, **env) as (base, _):

        def send(body: dict) -> dict:
            headers = {
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": body["method"],
                "Mcp-Name": body["params"]["name"],
                "Accept": "application/json, text/event-stream",
            }
            return requests.post(
                base + "/mcp", json=body, headers=headers, timeout=10
            ).json()

        _verify(send)
        # A binary alternative must not impose its own byte ceiling on JSON.
        payload = "a" * (1024 * 1024 + 16)
        Upstream.payload = json.dumps(payload).encode()
        request = message("tools/call", {"name": "mixed", "arguments": {}}, 100)
        assert send(request)["result"]["structuredContent"] == payload


@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_modern_response_wire(
    transport: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    out, _ = wire.build_transport(transport, tmp_path_factory, _document())
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    worker = threading.Thread(target=upstream.serve_forever, daemon=True)
    worker.start()
    try:
        env = {"TARGET_API_BASE_URL": f"http://127.0.0.1:{upstream.server_port}"}
        (_stdio if transport == "stdio" else _http)(out, env)
    finally:
        upstream.shutdown()
        upstream.server_close()
        worker.join(timeout=5)
