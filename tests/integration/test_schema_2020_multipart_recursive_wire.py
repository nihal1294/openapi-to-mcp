"""Recursive multipart assertions are enforced at both generated transports."""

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
def test_recursive_multipart_json_field_is_validated(tmp_path, transport) -> None:
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Recursive multipart", "version": "1"},
        "components": {
            "schemas": {
                "Node": {
                    "type": "object",
                    "properties": {
                        "value": {"type": "integer"},
                        "next": {"$ref": "#/components/schemas/Node"},
                    },
                    "required": ["value"],
                }
            }
        },
        "paths": {
            "/upload": {
                "post": {
                    "operationId": "upload",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "meta": {
                                            "type": "object",
                                            "properties": {
                                                "child": {
                                                    "$ref": "#/components/schemas/Node"
                                                }
                                            },
                                            "required": ["child"],
                                        }
                                    },
                                    "required": ["meta"],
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
        for value, invalid in [
            ({"value": 1, "next": {"value": 2}}, False),
            ({"value": 1, "next": {"value": "bad"}}, True),
        ]:
            response = await execute_mcp_server(
                ServerTestRequest(
                    transport,
                    "call",
                    {
                        "tool_name": "upload",
                        "tool_arguments": {"requestBody": {"meta": {"child": value}}},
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
