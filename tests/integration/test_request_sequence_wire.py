"""Verify finite itemSchema request bodies on generated MCP transports."""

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
from tests.integration.test_query_serialization import _build
from tests.integration.test_request_media_selection_wire import Capture

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
@pytest.mark.parametrize("validation", ["input", "none"])
def test_finite_sequence_wire(tmp_path: Path, transport: str, validation: str) -> None:
    item = {"$ref": "#/components/schemas/Item"}
    types = ("application/x-ndjson", "application/ndjson", "application/json-seq")
    spec = {
        "openapi": "3.2.0",
        "info": {"title": "Sequences", "version": "1"},
        "components": {
            "schemas": {
                "Item": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {"id": {"type": "integer"}},
                }
            }
        },
        "paths": {
            "/send": {
                "post": {
                    "operationId": "send",
                    "requestBody": {
                        "required": True,
                        "content": {media: {"itemSchema": item} for media in types},
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    out = tmp_path / "generated"
    result = CliRunner().invoke(
        cli,
        [
            "generate",
            "-o",
            str(source),
            "-d",
            str(out),
            "--transport",
            transport,
            "--runtime-validation",
            validation,
        ],
    )
    assert result.exit_code == 0, result.output
    _build(out)
    Capture.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def call(connection: ConnectionSettings, media: str, value: object) -> dict:
        result = await execute_mcp_server(
            ServerTestRequest(
                transport,
                "call",
                {
                    "tool_name": "send",
                    "tool_arguments": {
                        "requestBody": {"contentType": media, "value": value}
                    },
                },
                connection=connection,
            )
        )
        return result.get("result", result)

    async def exercise(connection: ConnectionSettings) -> None:
        for media in types:
            result = await call(
                connection, media, [{"id": 1, "name": "a\nb"}, {"id": 2}]
            )
            assert not result.get("isError", False), result
        assert not (await call(connection, types[0], [])).get("isError", False)
        invalid = await call(connection, types[0], [{"id": "bad"}])
        assert bool(invalid.get("isError", False)) == (validation == "input")
        oversized = [
            [{"id": 1}] * 1025,
            [{"id": 1, "text": "a" * 65536}],
        ]
        # The HTTP JSON-RPC envelope has its own 1 MiB limit.
        if transport == "stdio":
            oversized.append([{"id": 1, "text": "a" * 2000}] * 530)
        for value in oversized:
            result = await call(connection, types[0], value)
            assert result.get("isError") is True, result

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
    ndjson = b'{"id":1,"name":"a\\nb"}\n{"id":2}\n'
    sequence = b'\x1e{"id":1,"name":"a\\nb"}\n\x1e{"id":2}\n'
    expected = [
        ("/send", ndjson, types[0]),
        ("/send", ndjson, types[1]),
        ("/send", sequence, types[2]),
        ("/send", b"", types[0]),
    ]
    if validation == "none":
        expected.append(("/send", b'{"id":"bad"}\n', types[0]))
    assert Capture.requests == expected
