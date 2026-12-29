# Multipart form uploads

For a supported `multipart/form-data` request, provide each declared form field in
`requestBody`. Binary fields use an object with a base64-encoded `base64` value and
an optional `filename`. A binary array produces one part per item, in order:

```json
{
  "requestBody": {
    "caption": "Example",
    "files": [
      {"base64": "AAEC", "filename": "first.bin"},
      {"base64": "AwQ=", "filename": "second.bin"}
    ]
  }
}
```

Each filename must be a printable ASCII basename, without path separators or quote
characters. The server decodes canonical base64 and sends the resulting bytes; it
does not read files from the local filesystem. The combined part payload is limited
to 5 MiB, plus a bounded amount of multipart framing. Invalid input fails before
an upstream request is made.

The supported form schema is an object with declared fields: strings, numbers,
booleans, JSON objects, binary strings, and arrays of scalar, JSON object, or binary values.
For OpenAPI 3.1 and 3.2, an untyped field represents a raw binary part.
For OpenAPI 3.0, `type: string` with `format: binary` represents a raw binary
part. `contentEncoding: base64` and the OpenAPI 3.0 `format: byte` use a
canonical base64 string as the field value and emit a `Content-Transfer-Encoding:
base64` header. Scalar parts use `text/plain` by default and can use `application/json`, objects use
`application/json`, and binary parts use `application/octet-stream` by default.
Text and JSON part content types may specify UTF-8 as their charset; other
charsets are rejected. An encoding may choose a concrete content type for a binary part,
including valid media parameters; its bytes are sent unchanged. Scalar fields
also support `style: form`, `explode`, and `allowReserved`; multipart form
serialization sends their scalar values without URI percent-encoding. Static printable
part headers can be specified with a string `const` in the Header Object schema.
These literal header schemas may include annotations, but additional assertions
are rejected. The codec reserves `Content-Transfer-Encoding` and sets it only
when the part schema declares a supported encoding.
Nullable scalar or object values are supported when the part uses JSON encoding;
`null` is sent as the JSON text `null`. This also applies to repeated items and
nested parts. Nullable array containers, raw binary values, encoded values, and
nullable values using non-JSON or styled encodings are rejected during generation.

One nested `multipart/mixed` level is supported for repeated array parts using
`prefixItems` with `prefixEncoding`, and optional `items` with `itemEncoding`.
Positional constraints on an ordinary repeated field are unsupported; use the
supported nested multipart layout for positional parts. Schema references must
be pure references at every step, so sibling constraints are rejected instead
of discarded. Other nested and top-level positional layouts, dynamic part headers,
composed field schemas, and undeclared fields are unsupported. Generation
rejects these declarations rather than emitting a request with different wire
semantics. A request with multiple media types uses the media selector described
in the request-body guide.

The HTTP transport limits the entire incoming MCP request to 1 MiB. JSON
framing and base64 expansion count toward this limit, so the usable file size
over HTTP is smaller than the codec's 5 MiB limit. Stdio does not apply the HTTP
request limit.
