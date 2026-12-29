# Request body media

Generated tools accept a `requestBody` argument for operations that define a
request body. For a single supported media type, the argument is the value
specified by that media type's input schema.

When an operation offers multiple media types, select one explicitly:

```json
{
  "requestBody": {
    "contentType": "application/json",
    "value": {"name": "example"}
  }
}
```

Use an exact media type listed in the generated input schema. The selected
value must match that media type's schema. Optional request bodies may be
omitted.

Supported representations include JSON, plain text, URL-encoded forms, the
supported XML subset and multipart forms. Textual request bodies use UTF-8;
if a charset is declared, it must be UTF-8. Malformed or duplicate charset
parameters are rejected during generation. Raw binary content is sent unchanged. Raw binary bodies use an object with
a `base64` field containing canonical padded base64. The decoded body is
limited to 5 MiB. For example:

```json
{"requestBody": {"base64": "AAEC"}}
```

See the [form serialization](form-serialization.md) and
[multipart](multipart.md) guides for the supported field layouts. Media types,
references, schemas and streaming representations outside the supported
subsets are rejected during generation rather than assigned an unrelated
serializer.

The HTTP transport limits the entire incoming MCP request to 1 MiB. JSON
framing and base64 expansion count toward this limit, so the usable file size
over HTTP is smaller than the codec's 5 MiB limit. Stdio does not apply the HTTP
request limit.

OpenAPI 3.2 request bodies with `itemSchema` support finite snapshots of
`application/x-ndjson`, `application/ndjson`, and `application/json-seq`.
Provide an array of JSON values as `requestBody` (or as the selected `value`
when the operation offers multiple media types). Each item is checked against
`itemSchema` when input validation is enabled. With `--runtime-validation none`,
item schema validation is disabled, while the serialization limits remain in
force.

A snapshot may contain at most 1,024 items, with at most 64 KiB of UTF-8 JSON
per item and 1 MiB total on the wire, including delimiters. NDJSON uses one
JSON value followed by LF per item. JSON sequences use an RS byte before each
JSON value and LF after it. An empty array produces an empty body. This is a
finite request, not an indefinite stream. Streamable HTTP also applies its
1 MiB limit to the entire incoming JSON-RPC message, so its effective payload
limit can be lower. Combining `schema` with `itemSchema`,
custom item encodings, and other sequential media types is unsupported.
