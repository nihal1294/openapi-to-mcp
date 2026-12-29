"""Explicit capabilities allow initially empty catalogs to grow in one session."""

import asyncio
import json
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import MCPError

from openapi_to_mcp.cli import cli
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path

CATALOG = """\
import type { Catalog } from '../runtime/catalog.js';
let active = false;
export function activate() { active = true; }
export function getCatalog(): Catalog {
  return {
    resourcesEnabled: process.env.ENABLE_RESOURCES === 'yes',
    promptsEnabled: process.env.ENABLE_PROMPTS === 'yes',
    snapshot: () => active ? {
      resources: [{ resource: { name: 'status', uri: 'example://status' },
        read: async (uri) => ({ contents: [{ uri, text: 'ready' }] }) }],
      templates: [{ template: { name: 'items', uriTemplate: 'example://items/{id}' },
        read: async (uri, vars) => ({ contents: [{ uri, text: String(vars.id) }] }) }],
      prompts: [{ prompt: { name: 'greet' },
        get: async () => ({ messages: [{ role: 'user', content: { type: 'text', text: 'hello' } }] }) }],
    } : {},
  };
}
"""
TOOLS = """\
import type { CustomToolDefinition } from '../runtime/generated.js';
import { activate } from './catalog.js';
export function getCustomTools(): CustomToolDefinition[] {
  return [{ tool: { name: 'activate', inputSchema: { type: 'object' } },
    handler: async () => { activate(); return { content: [{ type: 'text', text: 'ok' }] }; } }];
}
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("empty-snapshot")
    spec = root / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "openapi": "3.0.3",
                "info": {"title": "Test", "version": "1"},
                "paths": {
                    "/test": {
                        "get": {
                            "operationId": "test",
                            "responses": {"200": {"description": "OK"}},
                        }
                    }
                },
            }
        )
    )
    output = root / "server"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(spec), "-d", str(output), "-t", "stdio"]
    )
    assert result.exit_code == 0, result.output
    (output / "src/custom/catalog.ts").write_text(CATALOG)
    (output / "src/custom/tools.ts").write_text(TOOLS)
    _build(output)
    return output


@pytest.mark.parametrize(
    ("resources", "prompts"),
    [(False, False), (True, False), (False, True), (True, True)],
)
def test_empty_snapshot_capabilities(
    project: Path, *, resources: bool, prompts: bool
) -> None:
    async def check() -> None:
        options = StdioServerParameters(
            command="node",
            args=[str(project / "build/index.js")],
            env={
                "TARGET_API_BASE_URL": "http://127.0.0.1:12345",
                "ENABLE_RESOURCES": "yes" if resources else "no",
                "ENABLE_PROMPTS": "yes" if prompts else "no",
            },
        )
        async with (
            stdio_client(options) as (read, write),
            ClientSession(read, write, read_timeout_seconds=5) as session,
        ):
            initialized = await session.initialize()
            assert (initialized.capabilities.resources is not None) == resources
            assert (initialized.capabilities.prompts is not None) == prompts
            assert initialized.capabilities.completions is None
            if resources:
                assert not (await session.list_resources()).resources
                assert not (await session.list_resource_templates()).resource_templates
            if prompts:
                assert not (await session.list_prompts()).prompts
            await session.call_tool("activate")
            if resources:
                assert (await session.list_resources()).resources[0].name == "status"
                assert (await session.list_resource_templates()).resource_templates[
                    0
                ].name == "items"
                assert (await session.read_resource("example://status")).contents[
                    0
                ].text == "ready"
                assert (await session.read_resource("example://items/one")).contents[
                    0
                ].text == "one"
            else:
                with pytest.raises(MCPError):
                    await session.list_resources()
            if prompts:
                assert (await session.list_prompts()).prompts[0].name == "greet"
                assert (await session.get_prompt("greet")).messages[
                    0
                ].content.text == "hello"
            else:
                with pytest.raises(MCPError):
                    await session.list_prompts()

    asyncio.run(check())
