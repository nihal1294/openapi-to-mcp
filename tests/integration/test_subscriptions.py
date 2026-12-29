"""Exercise the generated subscription publisher through its public API."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli


@pytest.mark.skipif(
    shutil.which("npm") is None or shutil.which("node") is None,
    reason="Node and npm are required for generated runtime subscription tests",
)
def test_subscription_publisher_is_opt_in_and_isolated(tmp_path: Path) -> None:
    output = tmp_path / "generated"
    result = CliRunner().invoke(
        cli,
        [
            "generate",
            "--openapi-json",
            "tests/resources/test_openapi.yaml",
            "--output-dir",
            str(output),
            "--transport",
            "stdio",
        ],
    )
    assert result.exit_code == 0, result.output
    source = output / "src/runtime/subscriptions.ts"
    assert source.exists()
    assert "subscriptions/listen" in source.read_text(encoding="utf-8")
    catalog_source = output / "src/custom/catalog.ts"
    assert "return {};" in catalog_source.read_text(encoding="utf-8")

    package = json.loads((output / "package.json").read_text(encoding="utf-8"))
    package["dependencies"]["@modelcontextprotocol/server"] = "2.6.0"
    (output / "package.json").write_text(
        json.dumps(package, indent=2) + "\n", encoding="utf-8"
    )
    subprocess.run(  # noqa: S603
        [
            shutil.which("npm") or "npm",
            "install",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
        ],
        cwd=output,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    catalog_source.write_text(
        """import type { Catalog } from '../runtime/catalog.js';

const listeners = new Set<(change: { kind: 'resource'; uri: string }) => void>();
(globalThis as { emitCatalogChange?: (change: { kind: 'resource'; uri: string }) => void }).emitCatalogChange = (change) => {
  for (const listener of listeners) listener(change);
};
setTimeout(() => {
  for (const listener of listeners) listener({ kind: 'resource', uri: 'example://one' });
}, 250);

export function getCatalog(): Catalog {
  return {
    subscriptions: { toolsListChanged: true, resourceSubscriptions: true },
    resources: [{
      resource: { uri: 'example://one', name: 'one' },
      read: async (uri) => ({ contents: [{ uri, text: 'one' }] }),
    }],
    changes: {
      subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
    },
  };
}
""",
        encoding="utf-8",
    )
    built = subprocess.run(  # noqa: S603
        [shutil.which("npm") or "npm", "run", "build"],
        cwd=output,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert built.returncode == 0, built.stdout + built.stderr

    script = """
import { createSubscriptionPublisher } from './build/runtime/subscriptions.js';

const calls = [];
const first = createSubscriptionPublisher({ toolsListChanged: true }, {
  notifier: {
    toolsChanged: () => calls.push('first-tools'),
    promptsChanged: () => calls.push('first-prompts'),
    resourcesChanged: () => calls.push('first-resources'),
    resourceUpdated: (uri) => calls.push(`first-resource:${uri}`),
  },
});
const secondCalls = [];
const second = createSubscriptionPublisher({ resourcesListChanged: true }, {
  notifier: {
    toolsChanged: () => secondCalls.push('second-tools'),
    promptsChanged: () => secondCalls.push('second-prompts'),
    resourcesChanged: () => secondCalls.push('second-resources'),
    resourceUpdated: (uri) => secondCalls.push(`second-resource:${uri}`),
  },
});
if (JSON.stringify(first.capabilities) !== JSON.stringify({ tools: { listChanged: true } })) throw Error('unexpected first capabilities');
if (JSON.stringify(second.capabilities) !== JSON.stringify({ resources: { listChanged: true } })) throw Error('unexpected second capabilities');
await first.notifyToolsChanged();
await first.notifyResourcesChanged();
await second.notifyResourcesChanged();
if (JSON.stringify(calls) !== JSON.stringify(['first-tools'])) throw Error('disabled channel published');
if (JSON.stringify(secondCalls) !== JSON.stringify(['second-resources'])) throw Error('publishers leaked across callers');
const legacyCalls = [];
const legacy = createSubscriptionPublisher({ resourceSubscriptions: true }, {
  server: {
    sendToolListChanged: async () => legacyCalls.push('legacy-tools'),
    sendPromptListChanged: async () => legacyCalls.push('legacy-prompts'),
    sendResourceListChanged: async () => legacyCalls.push('legacy-resources'),
    sendResourceUpdated: async ({ uri }) => legacyCalls.push(`legacy-resource:${uri}`),
  },
});
await legacy.notifyResourceUpdated('config://app');
if (JSON.stringify(legacyCalls) !== JSON.stringify(['legacy-resource:config://app'])) throw Error('legacy publisher did not emit');
first.dispose();
await first.notifyToolsChanged();
if (JSON.stringify(calls) !== JSON.stringify(['first-tools'])) throw Error('disposed publisher emitted');
const absent = createSubscriptionPublisher({ toolsListChanged: true });
let failed = false;
try { await absent.notifyToolsChanged(); } catch (error) { failed = String(error).includes('no publisher'); }
if (!failed) throw Error('missing explicit publisher was accepted');
"""
    checked = subprocess.run(  # noqa: S603
        [shutil.which("node") or "node", "--input-type=module", "--eval", script],
        cwd=output,
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr

    wire_script = (
        Path(__file__).parents[1] / "resources" / "modern_subscriptions_wire.mjs"
    ).read_text(encoding="utf-8")
    wire = subprocess.run(  # noqa: S603
        [shutil.which("node") or "node", "--input-type=module", "--eval", wire_script],
        cwd=output,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert wire.returncode == 0, wire.stdout + wire.stderr

    legacy_script = (
        Path(__file__).parents[1] / "resources" / "legacy_subscriptions_wire.mjs"
    ).read_text(encoding="utf-8")
    legacy = subprocess.run(  # noqa: S603
        [
            shutil.which("node") or "node",
            "--input-type=module",
            "--eval",
            legacy_script,
        ],
        cwd=output,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert legacy.returncode == 0, legacy.stdout + legacy.stderr

    modern_stdio_script = (
        Path(__file__).parents[1] / "resources" / "modern_stdio_subscriptions_wire.mjs"
    ).read_text(encoding="utf-8")
    modern_stdio = subprocess.run(  # noqa: S603
        [
            shutil.which("node") or "node",
            "--input-type=module",
            "--eval",
            modern_stdio_script,
        ],
        cwd=output,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert modern_stdio.returncode == 0, modern_stdio.stdout + modern_stdio.stderr
