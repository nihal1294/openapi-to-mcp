# Response media

Generated tools retain their existing text and object response behavior by default. Bodyless HEAD, 204 and 205 responses return an empty text block. A modern MCP request can also receive a JSON array, scalar or null as `structuredContent`; older protocol revisions use the text representation for these values.

Documented image and audio responses can be returned as MCP image and audio content blocks when the generated server receives their bytes. A successful response selected as binary, streaming or opt-in XML media has a 1 MiB limit, or the smaller configured response byte limit. Other responses use the configured response byte limit. An `application/octet-stream` response is returned as base64 text with its encoding and media type identified in `_meta.responseMedia`.

For OpenAPI 3.2 response media with `itemSchema`, the finite NDJSON (`application/x-ndjson` or `application/ndjson`), JSON text sequence (`application/json-seq`), and server-sent event (`text/event-stream`) profiles validate JSON data items against the converted schema when input validation is enabled. The server consumes a finite response, with at most 1,024 items and 64 KiB per item; it does not provide a live subscription. An invalid item fails the tool call. SSE structured items include `data`, `event`, and `id`, and include `retry` when supplied. The original stream text is returned as text content. Unsupported item schemas are not silently accepted.

To opt in to schema-guided XML decoding, set `x-mcp-xml: true` on a documented XML Media Type Object. Supported XML layouts are decoded and checked against their projected schema when runtime validation is enabled. Unsupported, malformed or schema-invalid XML is returned as text, as are XML responses when runtime validation is disabled. XML decoding is bounded and external entities are not resolved.

A response can opt in to selected upstream headers by setting `x-mcp-response-headers` on its operation to an array of names. Only `cache-control`, `content-language`, `etag`, `last-modified`, and `retry-after` are eligible. Returned values appear in `_meta.responseHeaders`; other headers are not copied. These bounded profiles do not cover every OpenAPI response or every MCP content type.

## Application-owned content blocks

Custom tool handlers can construct MCP content blocks with the generated `runtime/content_blocks.js` helpers. The helpers accept values supplied by application code; they do not interpret an upstream response as an instruction to create a link or resource.

```ts
import { resourceLink, textContent, embeddedTextResource } from '../runtime/content_blocks.js';

return {
  content: [
    textContent('The report is ready.', { annotations: { audience: ['user'] } }),
    resourceLink({ uri: 'https://example.com/reports/42', name: 'report' }),
    embeddedTextResource('Report contents', { uri: 'urn:example:report:42', mimeType: 'text/plain' }),
  ],
};
```

`imageContent` and `audioContent` accept bytes and a matching media type; `embeddedBlobResource` accepts bytes for an embedded binary resource. All constructors validate their output with the MCP SDK. Text and raw byte payloads are limited to 1 MiB each; metadata and annotations are limited to 16 KiB each. Resource links require absolute URIs. Constructors do not fetch or validate the contents of those URIs. Applications must apply their own authorization and decide what data to expose. The generated HTTP server limits incoming request bodies to 1 MiB. The helpers do not impose an aggregate response limit: for interoperability, keep the complete serialized result below 1 MiB where clients or intermediaries use that limit, allowing for JSON framing and base64 expansion. Client response limits can vary.
