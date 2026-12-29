"""Opt-in catalog capabilities work through the generated transports."""

import asyncio
import json
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from openapi_to_mcp.cli import cli
from tests.integration.http_health_support import running_server
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path

CATALOG = """\
import type { Catalog } from '../runtime/catalog.js';
export function getCatalog(): Catalog {
  return {
    pageSize: 1,
    paginationScope: () => 'test-session',
    authorize: (_kind, key, _caller, resource) =>
      !key.includes('secret') &&
      (resource?.uri === undefined || resource.variables?.id === 'one'),
    resources: ['one', 'two', 'secret'].map((name) => ({
      resource: { uri: `example://${name}`, name },
      read: async (uri: string) => ({ contents: [{ uri, text: name }] }),
    })),
    templates: [{
      template: { uriTemplate: 'example://items/{id}', name: 'items' },
      read: async (uri, variables) => ({ contents: [{ uri, text: String(variables.id) }] }),
      complete: async () => ['one', 'two'],
    }],
    prompts: [{
      prompt: { name: 'greet', arguments: [{ name: 'person', required: true }] },
      get: async (args) => ({ messages: [{ role: 'user', content: { type: 'text', text: `Hello ${args.person}` } }] }),
    }],
  };
}
"""


@pytest.mark.parametrize(
    ("transport", "scoped"),
    [("stdio", True), ("streamable-http", True), ("streamable-http", False)],
)
def test_catalog_wire(tmp_path: Path, transport: str, scoped: bool) -> None:  # noqa: FBT001, PLR0915
    spec = {
        "openapi": "3.0.3",
        "info": {"title": "Catalog", "version": "1"},
        "paths": {
            "/another": {
                "get": {
                    "operationId": "another",
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/test": {
                "get": {
                    "operationId": "test",
                    "responses": {"200": {"description": "OK"}},
                }
            },
        },
    }
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(spec))
    out = tmp_path / "server"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(source), "-d", str(out), "--transport", transport]
    )
    assert result.exit_code == 0, result.output
    custom = out / "src/custom/catalog.ts"
    catalog_text = (
        CATALOG
        if scoped
        else CATALOG.replace("    paginationScope: () => 'test-session',\n", "")
    )
    custom.write_text(catalog_text)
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
            initialized = await session.initialize()
            assert initialized.capabilities.resources is not None
            assert initialized.capabilities.prompts is not None
            assert initialized.capabilities.completions is not None
            if not scoped:
                with pytest.raises(MCPError):
                    await session.list_tools()
                with pytest.raises(MCPError):
                    await session.list_resources()
                return
            tool_page = await session.list_tools()
            assert len(tool_page.tools) == 1
            assert tool_page.next_cursor
            next_tools = await session.list_tools(
                params=types.PaginatedRequestParams(cursor=tool_page.next_cursor)
            )
            assert len(next_tools.tools) == 1
            assert tool_page.tools[0].name != next_tools.tools[0].name
            first = await session.list_resources()
            assert [item.uri for item in first.resources] == ["example://one"]
            assert first.next_cursor
            second = await session.list_resources(
                params=types.PaginatedRequestParams(cursor=first.next_cursor)
            )
            assert [item.uri for item in second.resources] == ["example://two"]
            with pytest.raises(MCPError):
                await session.list_prompts(
                    params=types.PaginatedRequestParams(cursor=first.next_cursor)
                )
            with pytest.raises(MCPError):
                await session.read_resource("example://secret")
            assert (await session.read_resource("example://items/one")).contents[
                0
            ].text == "one"
            with pytest.raises(MCPError):
                await session.read_resource("example://items/two")
            assert (await session.list_resource_templates()).resource_templates[
                0
            ].name == "items"
            assert (await session.list_prompts()).prompts[0].name == "greet"
            with pytest.raises(MCPError):
                await session.get_prompt("greet")
            assert (await session.get_prompt("greet", {"person": "Ada"})).messages[
                0
            ].content.text == "Hello Ada"
            completion = await session.complete(
                types.ResourceTemplateReference(
                    type="ref/resource", uri="example://items/{id}"
                ),
                {"name": "id", "value": "o"},
            )
            assert completion.completion.values == ["one", "two"]

    if transport == "stdio":
        asyncio.run(check())
    else:
        with running_server(out, TARGET_API_BASE_URL="http://127.0.0.1:12345") as (
            url,
            _,
        ):
            asyncio.run(check(url))
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(source), "-d", str(out), "--transport", transport]
    )
    assert result.exit_code == 0, result.output
    assert custom.read_text() == catalog_text
