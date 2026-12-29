# Parameter serialization

Generated tools use each OpenAPI parameter's location, style and explode setting
to construct the upstream request. Operation parameters override path-item
parameters with the same name and location. Schema-based path parameters support
`simple`, `label`, and `matrix`; query parameters support `form`, non-exploded
`spaceDelimited` and `pipeDelimited` arrays, and `deepObject` objects. Through
OpenAPI 3.1, `deepObject` requires `explode: true`; OpenAPI 3.2 ignores that
field for this style.
Header parameters use `simple`. Cookie parameters support primitive `form`
values and OpenAPI 3.2 `cookie` style, including exploded arrays and objects.
Cookie-style values must already be escaped for the Cookie header. Compound
form-style cookies and reserved expansion for cookies are not supported. Compound
parameter values should contain primitive values; nested arrays or objects do not
have a portable OpenAPI style representation.

Query form arrays with `explode: true` repeat the parameter name. Values are
percent-encoded before they are joined by a style delimiter, so a comma in a
value remains distinguishable from a comma between values. `allowReserved`
preserves eligible reserved characters in query values; characters that delimit
query fields and fragments remain encoded. Empty strings are sent as empty
values. Content-based parameters support `application/json` and `text/plain`.
Unsupported combinations are rejected during mapping rather than silently
serialized as another style.

Server declarations are selected from the operation, path item, and root in
that order, and their first server is used. Variable defaults are validated
before substitution. A relative server URL requires an explicit HTTP(S)
document location for resolution. A generated runtime uses a declared absolute
server only when its exact origin is listed in the comma-separated `MCP_ALLOWED_SERVER_ORIGINS` environment
variable. For example, `MCP_ALLOWED_SERVER_ORIGINS=https://api.example.com`
allows that origin. The explicitly configured `TARGET_API_BASE_URL` takes
precedence. Relative servers without an HTTP(S) document location fail closed.
Review the destination before enabling a spec-provided server.

Dot-only path parameter values (`.` and `..`) are rejected to prevent URL
normalization from escaping the selected server path.

Some OpenAPI 3.0 and 3.1 descriptions declare an array with `deepObject` and
omit `explode`, a combination the specification leaves undefined. When an
operation contains that declaration, the generator uses a bracket-form
compatibility profile: array items use repeated `name[]` keys, deep-object
properties use bracketed names, and compatible form values use the existing
form-style percent encoding. This profile is selected from the parameter
schema, independent of the API provider. Explicit non-form styles,
content-based parameters and `allowReserved` values retain their own encoding.
The profile describes emitted requests; it does not establish that an API
accepts the convention. Reserved expansion for these deep-object arrays is
rejected.
