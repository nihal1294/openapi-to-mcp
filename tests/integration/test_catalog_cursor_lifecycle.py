"""Cursor lifecycle preserves caller isolation and bounded capacity."""

import json
import shutil
import subprocess
from typing import TYPE_CHECKING

from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from tests.integration.test_query_serialization import _build

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = """\
import assert from 'node:assert/strict';
import { createCatalogPaginator } from './build/runtime/catalog_pagination.js';
import { withRequestCallerContext } from './build/runtime/request_context.js';

const catalog = { pageSize: 1, paginationScope: caller => caller.identity };
const page = createCatalogPaginator(catalog);
const read = (caller, kind = 'resources', cursor) => withRequestCallerContext(
  { identity: caller, transport: 'streamable-http' },
  async () => page(kind, ['first', 'second'], ['first', 'second'], cursor),
);

// Completed traversals must not accumulate, even for hundreds of distinct principals.
for (let i = 0; i < 300; i++) {
  const caller = `caller-${i}`;
  const first = await read(caller);
  assert.ok(first.nextCursor);
  assert.deepEqual((await read(caller, 'resources', first.nextCursor)).items, ['second']);
  await assert.rejects(read(caller, 'resources', first.nextCursor));
}
// Failed use by another caller, kind, or changed snapshot must not consume the token.
const first = await read('owner');
await assert.rejects(read('other', 'resources', first.nextCursor));
await assert.rejects(read('owner', 'prompts', first.nextCursor));
await assert.rejects(withRequestCallerContext(
  { identity: 'owner', transport: 'streamable-http' },
  async () => page('resources', ['changed', 'second'], ['changed', 'second'], first.nextCursor),
));
assert.deepEqual((await read('owner', 'resources', first.nextCursor)).items, ['second']);

// A caller can only displace their own oldest cursor, not another caller's.
const protectedCursor = (await read('protected')).nextCursor;
const owned = [];
for (let i = 0; i < 9; i++) owned.push((await read('noisy')).nextCursor);
await assert.rejects(read('noisy', 'resources', owned[0]));
assert.deepEqual((await read('protected', 'resources', protectedCursor)).items, ['second']);
assert.deepEqual((await read('noisy', 'resources', owned[1])).items, ['second']);

// Distinct abandoned traversals are bounded and expire without cross-caller eviction.
const otherCatalog = { pageSize: 1, paginationScope: caller => caller.identity };
const otherPage = createCatalogPaginator(otherCatalog);
const request = caller => withRequestCallerContext(
  { identity: caller, transport: 'streamable-http' },
  async () => otherPage('resources', ['one', 'two'], ['one', 'two']),
);
for (let i = 0; i < 256; i++) await request(`abandoned-${i}`);
await assert.rejects(request('new-caller'));
const actualNow = Date.now;
Date.now = () => actualNow() + 300_001;
try { assert.ok((await request('new-caller')).nextCursor); } finally { Date.now = actualNow; }
"""


def test_catalog_cursor_lifecycle(tmp_path: Path) -> None:
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "openapi": "3.0.3",
                "info": {"title": "Catalog", "version": "1"},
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
    output = tmp_path / "server"
    result = CliRunner().invoke(
        cli, ["generate", "-o", str(spec), "-d", str(output), "-t", "stdio"]
    )
    assert result.exit_code == 0, result.output
    _build(output)
    script = output / "cursor-test.mjs"
    script.write_text(SCRIPT)
    node = shutil.which("node")
    assert node is not None
    completed = subprocess.run(  # noqa: S603
        [node, str(script)],
        cwd=output,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
