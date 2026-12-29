"""OpenAPI 3.0 multipart bounds compile and validate in generated servers."""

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
def test_openapi30_multipart_exclusive_bounds(tmp_path, transport) -> None:
    spec = {
        "openapi": "3.0.3",
        "info": {"title": "multipart bounds", "version": "1"},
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
                                    "required": ["count", "asset", "serverFile"],
                                    "properties": {
                                        "count": {
                                            "type": "number",
                                            "minimum": 1,
                                            "exclusiveMinimum": True,
                                            "maximum": 5,
                                            "exclusiveMaximum": True,
                                        },
                                        "asset": {"type": "string", "format": "binary"},
                                        "serverFile": {
                                            "type": "string",
                                            "format": "binary",
                                            "readOnly": True,
                                        },
                                    },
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
        for count, invalid in ((2, False), (1, True), (5, True)):
            response = await execute_mcp_server(
                ServerTestRequest(
                    transport,
                    "call",
                    {
                        "tool_name": "upload",
                        "tool_arguments": {
                            "requestBody": {"count": count, "asset": {"base64": "YQ=="}}
                        },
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
    assert 'name="count"' in Capture.requests[0][1]
    assert 'name="asset"' in Capture.requests[0][1]
