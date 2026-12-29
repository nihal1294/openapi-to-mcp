"""Dynamic custom tool snapshots are refreshed at list and call boundaries."""

import asyncio
import json
from typing import TYPE_CHECKING

import pytest
import requests
from click.testing import CliRunner
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from openapi_to_mcp.cli import cli
from tests.integration.dynamic_catalog_fixtures import CATALOG, CUSTOM_TOOLS
from tests.integration.http_health_support import running_server
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_dynamic_tools_refresh(tmp_path: Path, transport: str) -> None:
    spec = {
        "openapi": "3.0.3",
        "info": {"title": "Dynamic Catalog", "version": "1"},
        "paths": {
            "/test": {
                "get": {
                    "operationId": "test",
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(spec))
    out = tmp_path / "server"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(source), "-d", str(out), "--transport", transport]
    )
    assert result.exit_code == 0, result.output
    (out / "src/custom/catalog.ts").write_text(CATALOG)
    (out / "src/custom/tools.ts").write_text(CUSTOM_TOOLS)
    _build(out)

    async def check(url: str | None = None) -> None:
        connection = (
            streamable_http_client(url + "/mcp")
            if url
            else stdio_client(
                StdioServerParameters(
                    command="node",
                    args=[str(out / "build/index.js")],
                    env={"TARGET_API_BASE_URL": "http://127.0.0.1:12345"},
                )
            )
        )
        async with (
            connection as (read, write),
            ClientSession(read, write, read_timeout_seconds=5) as session,
        ):
            await session.initialize()
            first = await session.list_tools()
            assert first.next_cursor
            names = [first.tools[0].name]
            cursor = first.next_cursor
            while cursor:
                page = await session.list_tools(
                    params=types.PaginatedRequestParams(cursor=cursor)
                )
                names.extend(tool.name for tool in page.tools)
                cursor = page.next_cursor
            assert "dynamic" in names
            assert "hidden" not in names
            assert (await session.call_tool("dynamic")).content[0].text == "version-0"
            with pytest.raises(MCPError):
                await session.call_tool("hidden")
            await session.call_tool("arm")
            with pytest.raises(MCPError):
                await session.call_tool("racy")
            assert (await session.call_tool("count")).content[0].text == "0"
            with pytest.raises(MCPError):
                await session.list_tools(
                    params=types.PaginatedRequestParams(cursor=first.next_cursor)
                )
            assert (await session.call_tool("dynamic")).content[0].text == "version-1"
            await session.call_tool("advance")
            with pytest.raises(MCPError):
                await session.call_tool("dynamic")
            await session.call_tool("advance")
            with pytest.raises(MCPError):
                await session.list_tools()

    if transport == "stdio":
        asyncio.run(check())
    else:
        with running_server(out, TARGET_API_BASE_URL="http://127.0.0.1:12345") as (
            url,
            _,
        ):
            asyncio.run(check(url))
        with running_server(out, TARGET_API_BASE_URL="http://127.0.0.1:12345") as (
            url,
            _,
        ):
            check_modern(url)


def check_modern(url: str) -> None:
    meta = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }

    def send(method, params):
        headers = {
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": method,
        }
        if method == "tools/call":
            headers["Mcp-Name"] = params["name"]
        response = requests.post(
            url + "/mcp",
            timeout=10,
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": method,
                "params": {**params, "_meta": meta},
            },
        )
        assert response.status_code == 200, response.text
        if "text/event-stream" in response.headers.get("content-type", ""):
            return [
                json.loads(line[5:].strip())
                for line in response.text.splitlines()
                if line.startswith("data:")
            ][-1]
        return response.json()

    first = send("tools/list", {})["result"]
    cursor = first["nextCursor"]
    assert len(send("tools/list", {"cursor": cursor})["result"]["tools"]) == 1
    assert (
        send("tools/call", {"name": "dynamic", "arguments": {}})["result"]["content"][
            0
        ]["text"]
        == "version-0"
    )
    send("tools/call", {"name": "arm", "arguments": {}})
    assert "error" in send("tools/call", {"name": "racy", "arguments": {}})
    assert (
        send("tools/call", {"name": "count", "arguments": {}})["result"]["content"][0][
            "text"
        ]
        == "0"
    )
    assert "error" in send("tools/list", {"cursor": cursor})
    assert (
        send("tools/call", {"name": "dynamic", "arguments": {}})["result"]["content"][
            0
        ]["text"]
        == "version-1"
    )
    send("tools/call", {"name": "advance", "arguments": {}})
    assert "error" in send("tools/call", {"name": "dynamic", "arguments": {}})
