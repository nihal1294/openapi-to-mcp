"""Exercise opt-in custom interactions on a generated stdio server."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli

ROOT = Path(__file__).resolve().parents[2]
TOOLS = """
import { inputRequired } from '@modelcontextprotocol/server';
import type { CustomToolDefinition } from '../runtime/generated.js';
import { InteractionStore } from '../runtime/interaction_state.js';
const store = new InteractionStore();
let effects = 0;
export function getCustomTools(): CustomToolDefinition[] {
  return [
    { tool: { name: 'interactive', inputSchema: { type: 'object' } },
      interactions: { store, trustedIdentity: () => 'test-principal' },
      handler: async (args, ctx) => {
        await ctx.progress(1, 2, 'ready');
        const schema = { type: 'object' as const, properties: { name: { type: 'string' as const } }, required: ['name'] };
        if (args.legacy) {
          const answer = await ctx.elicitLegacy({ mode: 'form', message: 'Name', requestedSchema: schema });
          return { content: [{ type: 'text', text: answer.action }] };
        }
        if (!ctx.resume) return await ctx.inputRequired({ name: inputRequired.elicit({ message: 'Name', requestedSchema: schema }) }, { step: 1 });
        const answer = ctx.resume.responses.name as { action?: string, content?: { name?: string } };
        if (answer?.action !== 'accept' || typeof answer.content?.name !== 'string') throw new Error('Invalid answer');
        effects += 1;
        return { content: [{ type: 'text', text: answer.content.name }] };
      } },
    { tool: { name: 'log_probe', inputSchema: { type: 'object' } },
      handler: async (_args, ctx) => {
        await ctx.log('debug', 'debug');
        await ctx.log('info', 'info');
        await ctx.log('error', 'error');
        return { content: [{ type: 'text', text: 'done' }] };
      } },
    { tool: { name: 'effect_count', inputSchema: { type: 'object' } },
      handler: async () => ({ content: [{ type: 'text', text: String(effects) }] }) },
  ];
}
"""

WIRE = r"""
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { once } from 'node:events';
const child = spawn(process.execPath, ['build/index.js'], { stdio: ['pipe', 'pipe', 'pipe'] });
let stderr = '';
child.stderr.on('data', (chunk) => { stderr += chunk; });
const lines = createInterface({ input: child.stdout });
const queue = [];
let wake;
lines.on('line', (line) => { queue.push(JSON.parse(line)); if (wake) { wake(); wake = undefined; } });
const next = async () => {
  while (!queue.length) {
    await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error('wire timeout: ' + stderr)), 5000);
      wake = () => { clearTimeout(timeout); resolve(); };
    });
  }
  return queue.shift();
};
const send = (body) => child.stdin.write(JSON.stringify({ jsonrpc: '2.0', ...body }) + '\n');
const mode = process.argv[2];
const meta = { 'io.modelcontextprotocol/protocolVersion': '2026-07-28',
  'io.modelcontextprotocol/clientInfo': { name: 'test', version: '1' },
  'io.modelcontextprotocol/clientCapabilities': { elicitation: { form: {}, url: {} } }, progressToken: 'token' };
try {
  if (mode === 'modern') {
    send({ id: 1, method: 'tools/call', params: { name: 'interactive', arguments: {}, _meta: meta } });
    const progress = await next();
    assert.equal(progress.method, 'notifications/progress');
    assert.equal(progress.params.progressToken, 'token');
    const pending = (await next()).result;
    assert.equal(pending.resultType, 'input_required');
    assert.equal(pending.inputRequests.name.method, 'elicitation/create');
    const params = { name: 'interactive', arguments: {}, requestState: pending.requestState,
      inputResponses: { name: { action: 'accept', content: { name: 'Alice' } } }, _meta: meta };
    send({ id: 2, method: 'tools/call', params });
    assert.equal((await next()).method, 'notifications/progress');
    assert.equal((await next()).result.content[0].text, 'Alice');
    send({ id: 3, method: 'tools/call', params });
    assert.ok((await next()).error);
    send({ id: 4, method: 'tools/call', params: { name: 'effect_count', arguments: {}, _meta: meta } });
    assert.equal((await next()).result.content[0].text, '1');
  } else {
    send({ id: 1, method: 'initialize', params: { protocolVersion: '2025-11-25',
      capabilities: { elicitation: mode.startsWith('legacy-bare') ? {} : { form: {} } }, clientInfo: { name: 'test', version: '1' } } });
    assert.ok((await next()).result);
    send({ method: 'notifications/initialized' });
    if (mode.startsWith('legacy-logging')) {
      const callLog = (id) => send({ id, method: 'tools/call', params: { name: 'log_probe', arguments: {} } });
      callLog(2);
      assert.equal((await next()).result.content[0].text, 'done');
      send({ id: 3, method: 'logging/setLevel', params: { level: 'warning' } });
      const level = await next();
      if (mode === 'legacy-logging-enabled') assert.ok(level.result);
      else assert.ok(level.error);
      callLog(4);
      if (mode === 'legacy-logging-enabled') {
        const logged = await next();
        assert.equal(logged.method, 'notifications/message');
        assert.equal(logged.params.data, 'error');
      }
      assert.equal((await next()).result.content[0].text, 'done');
    } else {
      send({ id: 2, method: 'tools/call', params: { name: 'interactive', arguments: { legacy: true }, _meta: { progressToken: 'old' } } });
      assert.equal((await next()).method, 'notifications/progress');
      const elicit = await next();
      assert.equal(elicit.method, 'elicitation/create');
      if (mode === 'legacy-bare-invalid' || mode.endsWith('-missing')) {
        const result = mode.endsWith('-missing') ? { action: 'accept' } : { action: 'accept', content: { name: 1 } };
        send({ id: elicit.id, result });
        assert.ok((await next()).error);
      } else if (mode === 'legacy-bare-accept') {
        send({ id: elicit.id, result: { action: 'accept', content: { name: 'Alice' } } });
        assert.equal((await next()).result.content[0].text, 'accept');
      } else {
        send({ id: elicit.id, result: { action: 'decline' } });
        assert.equal((await next()).result.content[0].text, 'decline');
      }
    }
  }
} finally {
  child.stdin.end();
  const timer = setTimeout(() => child.kill('SIGTERM'), 5000);
  if (child.exitCode === null && child.signalCode === null) await once(child, 'exit');
  clearTimeout(timer);
  lines.close();
}
"""


@pytest.mark.parametrize(
    "mode",
    [
        "modern",
        "legacy",
        "legacy-logging-enabled",
        "legacy-logging-disabled",
        "legacy-bare",
        "legacy-bare-invalid",
        "legacy-bare-missing",
        "legacy-form-missing",
        "legacy-bare-accept",
    ],
)
def test_interaction_wire(tmp_path: Path, mode: str) -> None:
    node, npm = shutil.which("node"), shutil.which("npm")
    assert node
    assert npm
    output = tmp_path / "server"
    result = CliRunner().invoke(
        cli,
        [
            "generate",
            "-o",
            str(ROOT / "examples/container/openapi.yaml"),
            "-d",
            str(output),
            "-t",
            "stdio",
        ],
    )
    assert result.exit_code == 0, result.output
    (output / "src/custom/tools.ts").write_text(TOOLS, encoding="utf-8")
    (output / "interaction-wire.mjs").write_text(WIRE, encoding="utf-8")
    for command in (
        [npm, "install", "--ignore-scripts", "--no-audit", "--no-fund"],
        [npm, "run", "build"],
        [node, "interaction-wire.mjs", mode],
    ):
        run = subprocess.run(  # noqa: S603
            command,
            cwd=output,
            env={
                **os.environ,
                "TARGET_API_BASE_URL": "http://127.0.0.1:1",
                "AUTH_DEMO_API_KEY": "test",
                "MCP_PROTOCOL_LOGGING": "true"
                if mode == "legacy-logging-enabled"
                else "false",
            },
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert run.returncode == 0, run.stdout + run.stderr
