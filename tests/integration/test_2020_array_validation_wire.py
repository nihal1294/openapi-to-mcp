"""2020-12 array assertions are enforced at both generated transports."""

import asyncio
import json
import threading
from http.server import ThreadingHTTPServer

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


@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_contains_is_enforced_on_wire(tmp_path, transport) -> None:
    spec = {
        "openapi": "3.2.1",
        "info": {"title": "Array test", "version": "1"},
        "jsonSchemaDialect": "https://spec.openapis.org/oas/3.2/dialect/2026-02-26",
        "paths": {
            "/items": {
                "post": {
                    "operationId": "items",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "values": {
                                            "type": "array",
                                            "items": {"type": "integer"},
                                            "contains": {
                                                "type": "integer",
                                                "minimum": 10,
                                            },
                                            "minContains": 2,
                                            "maxContains": 2,
                                        }
                                    },
                                    "required": ["values"],
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(spec))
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

    async def exercise(connection):
        listed = await execute_mcp_server(
            ServerTestRequest(transport, "list", connection=connection)
        )
        tools = listed.get("result", listed)["tools"]
        assert (
            tools[0]["inputSchema"]["properties"]["requestBody"]["properties"][
                "values"
            ]["minContains"]
            == 2
        )
        for values, invalid in [
            ([10, 11], False),
            ([10, 1], True),
            ([10, 11, 12], True),
        ]:
            response = await execute_mcp_server(
                ServerTestRequest(
                    transport,
                    "call",
                    {
                        "tool_name": "items",
                        "tool_arguments": {"requestBody": {"values": values}},
                    },
                    connection=connection,
                )
            )
            assert bool(response.get("result", response).get("isError")) == invalid, (
                response
            )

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
    assert len(Capture.requests) == 1
