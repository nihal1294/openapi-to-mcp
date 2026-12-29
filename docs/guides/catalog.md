# Resources and prompts

Generated servers expose only tools by default. To add resources, resource templates, prompts, or completion providers, edit the preserved `src/custom/catalog.ts` file. Return entries from `getCatalog()`; each entry supplies its MCP metadata and an explicit handler. No OpenAPI operation is automatically exposed as a resource or prompt.

```ts
import type { Catalog } from '../runtime/catalog.js';

export function getCatalog(): Catalog {
  return {
    pageSize: 50,
    resources: [{
      resource: { uri: 'example://status', name: 'Status', mimeType: 'text/plain' },
      read: async (uri) => ({ contents: [{ uri, text: 'Ready' }] }),
    }],
    templates: [{
      template: { uriTemplate: 'example://items/{id}', name: 'Item' },
      read: async (uri, variables) => ({ contents: [{ uri, text: String(variables.id) }] }),
      complete: async (argument) => argument.name === 'id' ? ['one', 'two'] : [],
    }],
    prompts: [{
      prompt: { name: 'greet', arguments: [{ name: 'person', required: true }] },
      get: async (args) => ({ messages: [{ role: 'user', content: { type: 'text', text: `Hello ${args.person}` } }] }),
    }],
  };
}
```

For a snapshot that starts empty and may add resources or templates later, set `resourcesEnabled: true`. Set `promptsEnabled: true` when prompts may be added later. These options advertise and register the corresponding capability from startup; without them, an initially empty snapshot does not expose it. Set `completionEnabled: true` separately if completion providers may be added later.

Catalog entries are public unless an `authorize(kind, key, caller)` callback is provided. It runs on both listing and use. The `caller` contains transport and an identity label; an HTTP identity header can be controlled by the requester and is **not authentication**. Supply a trusted application-specific authorization mechanism before exposing private data. Handlers also receive an abort signal and must honor it for cancellable work. Denied entries are omitted from listings and cannot be read or used for completion.

Resources, templates, and prompts use bounded pagination. Setting `pageSize` also opts the generated tools list into the same pagination limit; without it, tools retain their existing list behavior. Cursors are temporary, scoped to the running server process, the filtered list and a trusted pagination scope, and expire after five minutes. Authorization is checked again for each page; a cursor is not an authentication credential. A cursor is single-use once its next page is returned. Start a new listing if a page response is lost. Each caller can hold up to eight active cursors; creating another invalidates that caller’s oldest cursor. Abandoned cursors expire after five minutes, and a full shared store rejects new cursors without evicting other callers. A server restart invalidates cursors. Multi-process deployments need routing that keeps subsequent pages on the same process. HTTP catalogs requiring more than one page must configure `paginationScope(caller)` to return a stable, authenticated session or principal identifier from an application-owned trusted source; an identity header alone is not sufficient. Without that provider, HTTP pagination fails closed. Stdio uses its single local connection as the scope. Resource template matching uses the SDK's URI template implementation. Prompt arguments must be declared; required arguments must be present. Completion providers return at most 100 bounded strings. Cursors are stored in memory. Applications supply the catalog entries.

To publish resource updates and list changes, configure a catalog change source and enable the relevant [subscription channels](subscriptions.md#opt-in-channels).

## Dynamic custom tools

A `snapshot()` may also return `tools`, an array of `CustomToolDefinition` values, and a nonempty `toolsRevision`. Return a new revision whenever the dynamic tools' names, definitions, handlers, or visibility change. The revision must be stable while those values are unchanged. Treat revision updates and catalog updates as one atomic application operation. Dynamic tools cannot reuse a generated or preserved custom tool's name.

The server reads the current snapshot for every tools list and call. Existing tool access policy applies to dynamic tools; `authorize('tool', name, caller)` can impose an additional application-owned restriction. A paginated tools cursor is invalidated when the revision changes. Before invoking a dynamic handler, the server checks authorization and confirms that the revision is still current. A change after the handler starts is the handler's responsibility; use the supplied abort signal and application-side concurrency controls for longer work. Reusing a revision for changed definitions defeats these checks.

Use the configured catalog change source and `toolsListChanged` subscription option to notify clients when the dynamic list changes. The snapshot itself does not emit notifications. If a snapshot can add prompt or template completion providers after startup, set `completionEnabled: true` so completion is advertised and registered from the start.

## Client cache hints

Modern clients can reuse a static public list when the application explicitly
configures a hint such as `cacheHints: { 'tools/list': { ttlMs: 15000, cacheScope: 'public' } }`
on the catalog. The default is private with zero lifetime. Use a nonzero
lifetime only when the application can guarantee that the representation
remains valid for that time. Resource contents require private hints.

Authorization callbacks, snapshots, change sources, caller filtering and
trusted pagination scopes force private, zero-lifetime hints. Explicitly
paginated lists also stay private and uncached. This is independent of the
upstream HTTP response cache. Legacy clients do not receive these hints.
