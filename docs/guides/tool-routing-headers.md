# Tool routing headers

An operation can explicitly designate tool inputs for mirroring into MCP HTTP request headers. Set `x-mcp-headers` on the operation to a mapping from an input property name to an HTTP field-name suffix:

```yaml
x-mcp-headers:
  region: Region
  /requestBody/shard: Shard
```

A key beginning with `/` is a JSON Pointer through nested object properties. The generated tool schema marks the selected property with `x-mcp-header`; a client implementing MCP 2026-07-28 sends its value in `Mcp-Param-Region` or `Mcp-Param-Shard`. This is separate from OpenAPI upstream request headers and does not change those headers.

Only explicit mappings are used. Targets must be reachable through properties without references, arrays, composition, or conditionals, and have exactly one of the types `string`, `integer`, or `boolean`. Integer targets must already restrict all values to the IEEE 754 safe integer range using bounds, an enum, or a constant. Suffixes must be nonempty HTTP field-name tokens and case-insensitively unique. Recognizable credential names, password formats, and declared API-key names are rejected. Invalid mappings fail rather than silently publishing an invalid tool definition.

On modern Streamable HTTP requests, the server checks that present argument values match their mirrored headers and returns `HeaderMismatch` for missing, malformed, or conflicting values. Absent or null arguments do not require a header. This feature does not apply to legacy HTTP or stdio calls.

The selected values are visible to HTTP intermediaries. Never select passwords, API keys, tokens, personal information, or other sensitive data. Name-based checks cannot identify all sensitive values. Do not use these headers as an authentication or authorization mechanism.
