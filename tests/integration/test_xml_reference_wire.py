"""Check referenced XML layouts on the actual request wire."""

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
def test_referenced_xml_property_names_on_wire(tmp_path: Path, transport: str) -> None:
    reference = {"$ref": "#/components/schemas/PersonAlias"}
    schema = {
        "type": "object",
        "xml": {"name": "record"},
        "properties": {
            "owner": reference,
            "reviewer": reference,
            "team": {"type": "array", "items": reference},
        },
    }
    spec = {
        "openapi": "3.2.1",
        "info": {"title": "XML references", "version": "1"},
        "components": {
            "schemas": {
                "PersonAlias": {"$ref": "#/components/schemas/Person"},
                "Person": {
                    "type": "object",
                    "properties": {"name": {"$ref": "#/components/schemas/%4Eame"}},
                },
                "Name": {"type": "string"},
            }
        },
        "paths": {
            "/send": {
                "post": {
                    "operationId": "send",
                    "requestBody": {
                        "required": True,
                        "content": {"application/xml": {"schema": schema}},
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    output = tmp_path / "generated"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(path), "-d", str(output), "--transport", transport]
    )
    assert result.exit_code == 0, result.output
    _build(output)
    Capture.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def exercise(connection: ConnectionSettings) -> None:
        result = await execute_mcp_server(
            ServerTestRequest(
                transport,
                "call",
                {
                    "tool_name": "send",
                    "tool_arguments": {
                        "requestBody": {
                            "owner": {"name": "a&b"},
                            "reviewer": {"name": "<check>"},
                            "team": [{"name": "&lt;"}],
                        }
                    },
                },
                connection=connection,
            )
        )
        assert not result.get("result", result).get("isError", False), result

    try:
        env = {"TARGET_API_BASE_URL": f"http://127.0.0.1:{server.server_port}"}
        if transport == "stdio":
            asyncio.run(
                exercise(
                    ConnectionSettings(
                        server_cmd=f"node {output / 'build' / 'index.js'}", env=env
                    )
                )
            )
        else:
            with running_server(output, **env) as (url, _):
                asyncio.run(exercise(ConnectionSettings(endpoint_url=url + "/mcp")))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert not thread.is_alive()
    assert Capture.requests == [
        (
            "/send",
            b"<record><owner><name>a&amp;b</name></owner><reviewer><name>&lt;check&gt;</name></reviewer><team><name>&amp;lt;</name></team></record>",
            "application/xml",
        )
    ]
