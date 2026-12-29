"""Exercise interaction streams and continuation on generated modern HTTP."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import TYPE_CHECKING, Any

import pytest
import requests
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from tests.integration.http_health_support import running_server
from tests.integration.test_interaction_wire import ROOT, TOOLS

if TYPE_CHECKING:
    from pathlib import Path

META: dict[str, Any] = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {
        "elicitation": {"form": {}, "url": {}}
    },
}


CATALOG = """
import type { Catalog } from '../runtime/catalog.js';
import { getCustomTools } from './tools.js';

const source = getCustomTools().find(item => item.tool.name === 'interactive')!;
const dynamic = { ...source, tool: { ...source.tool, name: 'dynamic_interactive' } };
let revision = 0;
let attempt = 0;

export function getCatalog(): Catalog {
  return {
    snapshot: () => ({ toolsRevision: String(revision), tools: [dynamic] }),
    authorize: async (kind, name) => {
      if (kind !== 'tool' || name !== dynamic.tool.name) return true;
      await Promise.resolve();
      attempt += 1;
      if (attempt === 2) return false;
      if (attempt === 3) revision += 1;
      return true;
    },
  };
}
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output = tmp_path_factory.mktemp("interaction-http") / "server"
    result = CliRunner().invoke(
        cli,
        [
            "generate",
            "-o",
            str(ROOT / "examples/container/openapi.yaml"),
            "-d",
            str(output),
            "-t",
            "streamable-http",
        ],
    )
    assert result.exit_code == 0, result.output
    (output / "src/custom/tools.ts").write_text(TOOLS, encoding="utf-8")
    (output / "src/custom/catalog.ts").write_text(CATALOG, encoding="utf-8")
    npm = shutil.which("npm")
    assert npm
    for command in (
        [npm, "install", "--ignore-scripts", "--no-audit", "--no-fund"],
        [npm, "run", "build"],
    ):
        run = subprocess.run(  # noqa: S603
            command,
            cwd=output,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert run.returncode == 0, run.stdout + run.stderr
    return output


def _call(
    base: str, ident: int, name: str, params: dict[str, Any]
) -> list[dict[str, Any]]:
    response = requests.post(
        base + "/mcp",
        timeout=10,
        headers={
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/call",
            "Mcp-Name": name,
        },
        json={
            "jsonrpc": "2.0",
            "id": ident,
            "method": "tools/call",
            "params": {"name": name, **params},
        },
    )
    assert response.status_code == 200, response.text
    if "text/event-stream" in response.headers.get("content-type", ""):
        return [
            json.loads(line[5:].strip())
            for line in response.text.splitlines()
            if line.startswith("data:")
        ]
    return [response.json()]


def test_modern_http_continuation(project: Path) -> None:
    with running_server(project) as (base, _):
        no_progress = _call(base, 9, "interactive", {"arguments": {}, "_meta": META})
        assert len(no_progress) == 1
        assert no_progress[0]["result"]["resultType"] == "input_required"
        meta = {**META, "progressToken": "http-progress"}
        arguments = {"b": {"z": 1, "a": {"y": 2, "x": 3}}, "a": [{"d": 4, "c": 5}, 7]}
        first = _call(base, 1, "interactive", {"arguments": arguments, "_meta": meta})
        assert first[0]["method"] == "notifications/progress"
        assert first[0]["params"]["progressToken"] == "http-progress"
        pending = first[-1]["result"]
        assert pending["resultType"] == "input_required"
        params = {
            "arguments": {
                "a": [{"c": 5, "d": 4}, 7],
                "b": {"a": {"x": 3, "y": 2}, "z": 1},
            },
            "_meta": meta,
            "requestState": pending["requestState"],
            "inputResponses": {
                "name": {"action": "accept", "content": {"name": "Alice"}}
            },
        }
        reordered_array = {
            **params,
            "arguments": {**params["arguments"], "a": [7, {"c": 5, "d": 4}]},
        }
        assert "error" in _call(base, 8, "interactive", reordered_array)[-1]
        resumed = _call(base, 2, "interactive", params)
        assert resumed[-1]["result"]["content"][0]["text"] == "Alice"
        assert "error" in _call(base, 3, "interactive", params)[-1]
        assert (
            _call(base, 4, "effect_count", {"arguments": {}, "_meta": META})[-1][
                "result"
            ]["content"][0]["text"]
            == "1"
        )


@pytest.mark.parametrize("enabled", ["false", "true"])
def test_modern_http_logging(project: Path, enabled: str) -> None:
    with running_server(project, MCP_PROTOCOL_LOGGING=enabled) as (
        base,
        _,
    ):
        for level, expected in [(None, []), ("warning", ["error"])]:
            meta = {**META}
            if level:
                meta["io.modelcontextprotocol/logLevel"] = level
            messages = _call(base, 1, "log_probe", {"arguments": {}, "_meta": meta})
            logs = [
                msg["params"]["data"]
                for msg in messages
                if msg.get("method") == "notifications/message"
            ]
            assert logs == (expected if enabled == "true" else [])
            assert messages[-1]["result"]["content"][0]["text"] == "done"


def test_dynamic_continuation_survives_denial_and_revision_change(
    project: Path,
) -> None:
    with running_server(project) as (base, _):
        name = "dynamic_interactive"
        call = {"arguments": {}, "_meta": META}
        pending = _call(base, 1, name, call)[-1]["result"]
        resume = {
            **call,
            "requestState": pending["requestState"],
            "inputResponses": {
                "name": {"action": "accept", "content": {"name": "Alice"}}
            },
        }
        assert _call(base, 2, name, resume)[-1]["error"]["code"] == -32601
        assert _call(base, 3, name, resume)[-1]["error"]["code"] == -32602
        assert (
            _call(base, 4, "effect_count", call)[-1]["result"]["content"][0]["text"]
            == "0"
        )
        assert (
            _call(base, 5, name, resume)[-1]["result"]["content"][0]["text"] == "Alice"
        )
        assert "error" in _call(base, 6, name, resume)[-1]
        assert (
            _call(base, 7, "effect_count", call)[-1]["result"]["content"][0]["text"]
            == "1"
        )
