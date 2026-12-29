"""Generated servers preserve nonrecursive reference annotation scope."""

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
def test_unevaluated_siblings_on_wire(tmp_path, transport) -> None:
    schemas = {
        "Object": {
            "type": "object",
            "properties": {"x": {"type": "integer"}},
            "required": ["x"],
        },
        "Tuple": {
            "type": "array",
            "prefixItems": [{"type": "string"}, {"type": "integer"}],
        },
    }
    paths = {}
    for name, keyword in (
        ("Object", "unevaluatedProperties"),
        ("Tuple", "unevaluatedItems"),
    ):
        paths[f"/{name}"] = {
            "post": {
                "operationId": name.lower(),
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "$ref": f"#/components/schemas/{name}",
                                keyword: False,
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "OK"}},
            }
        }
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Reference scope", "version": "1"},
        "components": {"schemas": schemas},
        "paths": paths,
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
        for name, value, invalid in [
            ("object", {"x": 1}, False),
            ("object", {"x": "bad"}, True),
            ("object", {"x": 1, "extra": 2}, True),
            ("tuple", ["a", 2], False),
            ("tuple", [1], True),
            ("tuple", ["a", 2, 3], True),
        ]:
            response = await execute_mcp_server(
                ServerTestRequest(
                    transport,
                    "call",
                    {"tool_name": name, "tool_arguments": {"requestBody": value}},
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
    assert len(Capture.requests) == 2
