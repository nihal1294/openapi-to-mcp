"""Custom tool and catalog fixtures for registry wire checks."""

CATALOG = """\
import type { Catalog } from '../runtime/catalog.js';
let version = 0;
let armed = false;
let effects = 0;
export function advance() { version += 1; }
export function arm() { armed = true; }
export function count() { return effects; }
export function getCatalog(): Catalog {
  return {
    pageSize: 1,
    paginationScope: () => 'test-session',
    authorize: (kind, name) => {
      if (kind === 'tool' && name === 'racy' && armed) { armed = false; version += 1; }
      return kind !== 'tool' || name !== 'hidden';
    },
    snapshot: () => ({
      toolsRevision: String(version),
      tools: version < 2 ? [
        { tool: { name: 'dynamic', inputSchema: { type: 'object' } },
          handler: async () => ({ content: [{ type: 'text', text: `version-${version}` }] }) },
        { tool: { name: 'racy', inputSchema: { type: 'object' } },
          handler: async () => { effects += 1; return { content: [{ type: 'text', text: 'ran' }] }; } },
        { tool: { name: 'hidden', inputSchema: { type: 'object' } },
          handler: async () => ({ content: [{ type: 'text', text: 'secret' }] }) },
      ] : version >= 3 ? [{ tool: { name: 'test', inputSchema: { type: 'object' } },
        handler: async () => ({ content: [] }) }] : [],
    }),
  };
}
"""

CUSTOM_TOOLS = """\
import type { CustomToolDefinition } from '../runtime/generated.js';
import { advance, arm, count } from './catalog.js';
export function getCustomTools(): CustomToolDefinition[] {
  return [{ tool: { name: 'advance', inputSchema: { type: 'object' } },
    handler: async () => { advance(); return { content: [{ type: 'text', text: 'ok' }] }; } },
    { tool: { name: 'arm', inputSchema: { type: 'object' } }, handler: async () => { arm(); return { content: [] }; } },
    { tool: { name: 'count', inputSchema: { type: 'object' } }, handler: async () => ({ content: [{ type: 'text', text: String(count()) }] }) }];
}
"""
