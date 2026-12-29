"""Exercise the generated interaction helpers against the installed SDK."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from click.testing import CliRunner

from openapi_to_mcp.cli import cli

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = r"""
import assert from 'node:assert/strict';
import { inputRequired } from '@modelcontextprotocol/server';
import { createInteractionContext } from './build/interaction.js';
import { InteractionStore } from './build/interaction_state.js';

const store = new InteractionStore(5000, 10);
const notifications = [];
const logs = [];
const controller = new AbortController();
const meta = {
  'io.modelcontextprotocol/protocolVersion': '2026-07-28',
  'io.modelcontextprotocol/clientCapabilities': { elicitation: { form: {}, url: {} } },
  'io.modelcontextprotocol/logLevel': 'info',
};
function make({ token, responses, identity = 'alice', envelope = meta, progressToken = 'p', legacyLogLevel } = {}) {
  const ctx = { mcpReq: {
    signal: controller.signal, envelope, _meta: { progressToken: progressToken === null ? undefined : progressToken },
    requestState: () => token, inputResponses: responses,
    notify: async (message) => { notifications.push(message); },
    log: async (...args) => { logs.push(args); },
    elicitInput: async () => ({ action: 'decline' }),
  }};
  const options = { toolName: 'action', args: { id: 1 }, store, trustedIdentity: () => identity,
    legacyCapabilities: { elicitation: { form: {}, url: {} } }, legacyLogLevel };
  return createInteractionContext(ctx, options);
}
const first = await make();
await first.context.progress(1, 4);
await first.context.progress(2, 4);
await assert.rejects(() => first.context.progress(2, 4));
await assert.rejects(() => first.context.progress(5, 4));
assert.deepEqual(notifications.map((n) => n.params.progress), [1, 2]);
await first.context.log('info', 'ready');
assert.equal(logs.length, 1);
const form = inputRequired.elicit({ message: 'Name', requestedSchema: {
  type: 'object', properties: { name: { type: 'string' } }, required: ['name'],
}});
const url = inputRequired.elicitUrl({ message: 'Continue', url: 'https://example.com/' });
const pending = await first.context.inputRequired({ form, url }, { step: 1 });
assert.equal(pending.resultType, 'input_required');
await first.close();
await assert.rejects(() => first.context.progress(3, 4));
const responses = { form: { action: 'accept', content: { name: 'A' } }, url: { action: 'accept' } };
await assert.rejects(() => make({ token: pending.requestState + 'x', responses }));
await assert.rejects(() => make({ token: pending.requestState, responses, identity: 'bob' }));
await assert.rejects(() => make({ token: pending.requestState, responses: { form: responses.form } }));
const next = await make({ token: pending.requestState, responses });
assert.deepEqual(next.context.resume.state, { step: 1 });
assert.deepEqual(next.context.resume.responses, responses);
await assert.rejects(() => make({ token: pending.requestState, responses }));
await next.close();
const missing = await make({ envelope: { ...meta, 'io.modelcontextprotocol/clientCapabilities': {} } });
await assert.rejects(() => missing.context.inputRequired({ form }, {}));
await missing.close();
const quiet = await make({ envelope: { ...meta, 'io.modelcontextprotocol/logLevel': undefined }, progressToken: null });
await quiet.context.progress(1, 2);
assert.equal(notifications.length, 2);
await quiet.context.log('error', 'hidden');
assert.equal(logs.length, 1);
await quiet.close();
const bounded = new InteractionStore(1000, 1);
bounded.issue('t', 'a', '{}', {}, ['x']);
assert.throws(() => bounded.issue('t', 'a', '{}', {}, ['x']));
assert.throws(() => new InteractionStore().issue('t', 'a', '{}', 'x'.repeat(17000), ['x']));
const expired = new InteractionStore(1);
const expiredToken = expired.issue('t', 'a', '{}', {}, ['x']);
await new Promise((resolve) => setTimeout(resolve, 5));
assert.throws(() => expired.consume(expiredToken, 't', 'a', '{}', ['x']));
let issued = false;
const provider = {
  async issue(tool, identity, args, state, keys) { assert.match(args, /^[0-9a-f]{64}$/); issued = true; return store.issue(tool, identity, args, state, keys); },
  async consume(token, tool, identity, args, keys) { return store.consume(token, tool, identity, args, keys); },
};
const custom = await createInteractionContext({ mcpReq: { signal: controller.signal, envelope: meta,
  requestState: () => undefined, notify: async () => {}, log: async () => {} } },
  { toolName: 'action', args: { privateValue: 'example' }, store: provider, trustedIdentity: () => 'alice' });
const customPending = await custom.context.inputRequired({ form }, { step: 2 });
assert.equal(issued, true);
await custom.close();
const customResume = await createInteractionContext({ mcpReq: { signal: controller.signal, envelope: meta,
  requestState: () => customPending.requestState, inputResponses: { form: { action: 'decline' } },
  notify: async () => {}, log: async () => {} } },
  { toolName: 'action', args: { privateValue: 'example' }, store: provider, trustedIdentity: () => 'alice' });
assert.deepEqual(customResume.context.resume.state, { step: 2 });
await customResume.close();
const bare = await make({ envelope: { ...meta, 'io.modelcontextprotocol/clientCapabilities': { elicitation: {} } } });
assert.equal((await bare.context.inputRequired({ form }, {})).resultType, 'input_required');
await bare.close();
const legacy = await make({ envelope: {} });
assert.equal((await legacy.context.elicitLegacy({ mode: 'form', message: 'Name',
  requestedSchema: { type: 'object', properties: {} } })).action, 'decline');
await legacy.context.log('error', 'not-requested');
assert.equal(notifications.length, 2);
await legacy.close();
const legacyForm = { message: 'Name', requestedSchema: {
  type: 'object', properties: { name: { type: 'string' } }, required: ['name'],
} };
const accepted = { action: 'accept' };
const legacyRequest = { signal: controller.signal, requestState: () => undefined };
const legacyBare = await createInteractionContext({ mcpReq: { ...legacyRequest, send: async () => accepted } },
  { toolName: 'action', args: {}, legacyCapabilities: { elicitation: {} } });
await assert.rejects(() => legacyBare.context.elicitLegacy(legacyForm), /missing form content/);
accepted.content = {};
await assert.rejects(() => legacyBare.context.elicitLegacy(legacyForm), /requested schema/);
accepted.content = { name: 'Alice' };
assert.equal((await legacyBare.context.elicitLegacy(legacyForm)).content.name, 'Alice');
await legacyBare.close();
const links = await createInteractionContext({ mcpReq: {
  ...legacyRequest, elicitInput: async () => ({ action: 'accept' }),
} }, { toolName: 'action', args: {}, legacyCapabilities: { elicitation: { url: {} } } });
assert.equal((await links.context.elicitLegacy({
  mode: 'url', message: 'Continue', url: 'https://example.com/', elicitationId: 'link',
})).action, 'accept');
await links.close();
const legacyLogged = await make({ envelope: {}, legacyLogLevel: 'warning' });
await legacyLogged.context.log('info', 'filtered');
await legacyLogged.context.log('error', 'emitted');
assert.equal(notifications.length, 3);
assert.equal(notifications[2].method, 'notifications/message');
assert.equal(notifications[2].params.data, 'emitted');
await legacyLogged.close();
controller.abort();
await assert.rejects(() => make({ token: 'bad', responses }));
"""


def test_interaction_runtime(tmp_path: Path) -> None:
    node, npm = shutil.which("node"), shutil.which("npm")
    assert node
    assert npm
    output = tmp_path / "project"
    result = CliRunner().invoke(
        cli,
        [
            "generate",
            "-o",
            str(ROOT / "examples/container/openapi.yaml"),
            "-d",
            str(output),
        ],
    )
    assert result.exit_code == 0, result.output
    # Compile this boundary independently of unrelated generated server handlers.
    for name in ("interaction", "interaction_state"):
        template = ROOT / f"openapi_to_mcp/templates/src/runtime/{name}.ts.j2"
        (output / "src/runtime" / f"{name}.ts").write_text(template.read_text())
    (output / "interaction-test.mjs").write_text(SCRIPT)
    commands = [
        [npm, "install", "--ignore-scripts", "--no-audit", "--no-fund"],
        [
            node,
            str(output / "node_modules/typescript/bin/tsc"),
            "--ignoreConfig",
            "--module",
            "NodeNext",
            "--moduleResolution",
            "NodeNext",
            "--target",
            "ES2022",
            "--skipLibCheck",
            "--strict",
            "--types",
            "node",
            "--outDir",
            "build",
            "src/runtime/interaction.ts",
            "src/runtime/interaction_state.ts",
        ],
        [node, "interaction-test.mjs"],
    ]
    for command in commands:
        run = subprocess.run(  # noqa: S603
            command,
            cwd=output,
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert run.returncode == 0, run.stdout + run.stderr
