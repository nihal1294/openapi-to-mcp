"""Ensure protocol cache hints never widen access to dynamic tool lists."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import requests
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from tests.integration.http_health_support import running_server
from tests.integration.test_modern_protocol import message
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path

CATALOG = """
import type { Catalog } from '../runtime/catalog.js';

export function getCatalog(): Catalog {
  return {
    cacheHints: { 'tools/list': { ttlMs: 15000, cacheScope: 'public' } },
    ...(process.env.TEST_DYNAMIC === 'events' ? { changes: { subscribe: () => () => {} } } : {}),
    ...(process.env.TEST_DYNAMIC === 'yes' ? { snapshot: () => ({}) } : {})
  };
}
"""


@pytest.fixture(scope="module")
def hint_server(tmp_path_factory: pytest.TempPathFactory) -> Path:
    project = tmp_path_factory.mktemp("catalog-cache") / "server"
    result = CliRunner().invoke(
        cli,
        [
            "generate",
            "-o",
            "examples/container/openapi.yaml",
            "-d",
            str(project),
            "--transport",
            "streamable-http",
        ],
    )
    assert result.exit_code == 0, result.output
    (project / "src/custom/catalog.ts").write_text(CATALOG, encoding="utf-8")
    _build(project)
    return project


@pytest.mark.parametrize(
    ("dynamic", "lifetime", "scope"),
    [
        ("no", 15000, "public"),
        ("yes", 0, "private"),
        ("events", 0, "private"),
    ],
)
def test_client_cache_hints(
    hint_server: Path, dynamic: str, lifetime: int, scope: str
) -> None:
    headers = {
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": "tools/list",
        "Accept": "application/json, text/event-stream",
    }
    with running_server(hint_server, TEST_DYNAMIC=dynamic) as (url, _):
        result = requests.post(
            url + "/mcp", headers=headers, json=message("tools/list"), timeout=10
        ).json()["result"]
        assert result["cacheScope"] == scope
        assert result["ttlMs"] == lifetime
