# Generated server subscriptions

Generated servers use the Model Context Protocol 2026-07-28 subscription
pattern when subscriptions are explicitly enabled by the application. The
`subscriptions/listen` request, acknowledgement, subscription identifier,
requested-event filtering, and stream teardown are handled by
`@modelcontextprotocol/server` 2.6.0. Modern listeners use the SDK's subscription registry.

## Opt-in channels

`src/runtime/subscriptions.ts` exposes `SubscriptionConfig` and
`subscriptionCapabilities` for the server configuration layer:

```ts
const config = {
  toolsListChanged: true,
  resourcesListChanged: true,
  resourceSubscriptions: true,
};
```

All flags default to `false`. A channel that is not explicitly enabled is not
advertised in `server/discover` or initialization capabilities, and its
publisher method is a no-op. `resourceSubscriptions` enables targeted
`notifications/resources/updated`; `resourcesListChanged` enables
`notifications/resources/list_changed`. These are separate choices.

When a catalog has an authorization callback, URI subscriptions are disabled
unless the application also sets `resourceSubscriptionsAuthorized: true` and
has independently established that every subscribed URI is public or
pre-authorized. The SDK filters by URI, not by the generated catalog's caller
authorization callback, so the generated runtime does not guess that an
authorized client may receive another caller's resource-change signal.

The catalog configuration remains application-owned. A catalog or registry
must explicitly opt into a channel before a list mutation can publish an
event. Empty resources, prompts, and completion handlers do not acquire a
capability merely because the SDK exports the corresponding type.

## Publishing changes

Create one publisher for the server instance and call the relevant method only
after the application has atomically accepted the catalog change:

```ts
const publisher = createSubscriptionPublisher(config, { server });
await publisher.notifyToolsChanged();
await publisher.notifyResourcesChanged();
await publisher.notifyResourceUpdated('config://app');
```

Modern stateless HTTP must pass the transport-owned `ServerNotifier` returned
by `createMcpHandler` instead of attempting to send from a disconnected
per-request `Server` instance. Stdio and stateful legacy HTTP use the connected
low-level server's `sendToolListChanged`, `sendPromptListChanged`,
`sendResourceListChanged`, and `sendResourceUpdated` methods. If both are
provided, the notifier is preferred.

The publisher has no ambient global state. Each generated server receives its
own explicit publisher and `dispose()` makes later publishes no-ops. The SDK's
subscription router is responsible for per-caller filters, acknowledgement
ordering, subscription IDs, and disconnect cleanup; callers should not copy
those responsibilities into a catalog or resource handler.

## Boundaries

This hook publishes a change signal; it does not infer that an OpenAPI GET
operation is a resource, invent a resource URI, or authorize a caller. Catalog
handlers must continue to enforce their own authorization and bounded input
rules. A resource update is sent only for the exact URI supplied by the
application, and only to clients whose 2026-07-28 subscription requested that
URI.

Legacy connections use `resources/subscribe` and `resources/unsubscribe`.
A subscription requires a known authorized resource or template match. Each
connection can track at most 64 distinct URIs. Unsubscribing or closing the
connection stops delivery. For caller-specific resources, keep URI
subscriptions disabled unless the event source can independently guarantee
that every URI it publishes is public.

Generated OpenAPI tools stay fixed for the lifetime of the project.
Application-owned tools may change through a [versioned catalog snapshot](catalog.md).
Publish a tools-list change only after replacing the snapshot and revision.
