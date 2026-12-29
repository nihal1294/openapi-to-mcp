<p align="center">
  <img src="https://raw.githubusercontent.com/nihal1294/openapi-to-mcp/master/docs/images/openapi-to-mcp.png" alt="OpenAPI to MCP logo" width="200"/>
</p>

<h1 align="center">OpenAPI → MCP Server</h1>

<p align="center">
  <a href="https://github.com/nihal1294/openapi-to-mcp/actions/workflows/ci.yml?query=branch%3Amaster"><img alt="CI" src="https://github.com/nihal1294/openapi-to-mcp/actions/workflows/ci.yml/badge.svg?branch=master"></a>
  <a href="https://pypi.org/project/openapi-to-mcp-cli/"><img alt="PyPI version" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fpypi.org%2Fpypi%2Fopenapi-to-mcp-cli%2Fjson&amp;query=%24.info.version&amp;label=PyPI&amp;prefix=v&amp;color=orange&amp;cacheSeconds=300"></a>
  <a href="https://pypistats.org/packages/openapi-to-mcp-cli"><img alt="PyPI downloads per month" src="https://img.shields.io/pypi/dm/openapi-to-mcp-cli?label=PyPI%20downloads"></a>
  <a href="https://github.com/nihal1294/openapi-to-mcp/blob/master/LICENSE"><img alt="License" src="https://img.shields.io/github/license/nihal1294/openapi-to-mcp"></a>
</p>

Standalone CLI for diagnosing, diffing, generating, running, and testing Node.js/TypeScript MCP servers from OpenAPI specifications.

## Install

Install [`openapi-to-mcp-cli`](https://pypi.org/project/openapi-to-mcp-cli/) from PyPI. Requires Python 3.14+;
building and running generated servers also requires Node.js 22+ and npm.

```bash
uv tool install openapi-to-mcp-cli
openapi-to-mcp --help
```

The installed command remains `openapi-to-mcp`. For one-off use:

```bash
uvx --from openapi-to-mcp-cli openapi-to-mcp --help
```

See the [installation guide](https://nihal1294.github.io/openapi-to-mcp/installation/)
for upgrades, tagged Git installs, and release artifacts.

## Quickstart

Generate a reusable project:

```bash
openapi-to-mcp generate \
  --openapi-json ./openapi.yaml \
  --output-dir ./generated-server
```

Run directly from a spec:

```bash
openapi-to-mcp run \
  --openapi-json https://petstore3.swagger.io/api/v3/openapi.json \
  --target-api-base-url https://petstore3.swagger.io/api/v3
```

Smoke-test a running server:

```bash
openapi-to-mcp test-server \
  --transport streamable-http \
  --host 127.0.0.1 \
  --port 8080 \
  --mcp-endpoint /mcp \
  --list-tools
```

## Documentation

Public product documentation lives on GitHub Pages:

- Docs home: [nihal1294.github.io/openapi-to-mcp](https://nihal1294.github.io/openapi-to-mcp/)

## Current capabilities

- `stdio` and `streamable-http` generation targets
- spec-readiness diagnostics with `doctor`
- MCP-surface comparison with `diff`
- repeatable generation policy with `mcpgen.yaml`
- preserved custom tools and optional [catalogs](docs/guides/catalog.md) for resources, prompts and completions
- [interactive handlers](docs/guides/interactions.md) and [subscriptions](docs/guides/subscriptions.md)
- richer generated tool descriptions and input examples from spec metadata
- optional grouped tool names with first-tag prefixes
- optional request-scoped tool allowlists for streamable-http callers
- optional redacted audit logs for request and response payloads
- optional retry budgets and circuit breakers for safe upstream calls
- reviewable performance presets built on top of the explicit runtime controls
- strict mode by default with `generation_report.json`
- generated auth env mapping for `apiKey`, bearer, OAuth2, and OpenID Connect
- generated runtime controls for concurrency, queueing, timeout, bounded caching, rate limiting, retries, and circuit breakers
- generated-server E2E coverage against a local mock API
- CLI E2E coverage for `generate`, `run`, and `test-server`
- version-aware PyPI and GitHub Releases automation on `master`

## Swagger 2 support

Swagger 2 response-only operations and base URL fields are supported. Convert operations that use Swagger 2 body or form parameters, top-level parameter types, security definitions, or unsupported protocol overrides to OpenAPI 3 before generating. Run `openapi-to-mcp doctor` to identify the affected operation and field.

## OpenAPI compatibility

Common OpenAPI 3.x input is accepted, but this does not imply full OpenAPI 3.x
conformance. The currently tested compatibility surface is:

| OpenAPI version | Fixed HTTP operations | OpenAPI 3.2 `additionalOperations` | OpenAPI 3.2 `QUERY` | `in: querystring` parameters |
| --- | --- | --- | --- | --- |
| 3.0.4 | Supported | Not applicable | Not applicable | Not applicable |
| 3.1.2 | Supported | Not applicable | Not applicable | Not applicable |
| 3.2.1 | Supported | Uppercase HTTP tokens supported; reserved, invalid, mixed-case and CONNECT methods diagnosed | Supported | Supported for URL-encoded form, JSON, and text; [see supported subset](https://nihal1294.github.io/openapi-to-mcp/guides/form-serialization/) |

Regenerating servers can change URL-encoded body field names from earlier
bracketed forms such as `tags[]` and `object[key]`. Check affected endpoints
before regeneration; see the [migration guide](https://nihal1294.github.io/openapi-to-mcp/guides/form-serialization/#migration).

Use `openapi-to-mcp doctor` before generation to identify constructs outside this
surface. OpenAPI 3.2 tools can advertise an object-shaped MCP `outputSchema`
when all documented successes have compatible JSON object schemas. Distinct
object outcomes use `anyOf`. Mixed, bodyless and streaming outcomes retain the
text fallback without an output schema.

### Request formats

When an operation accepts several request formats, pass `requestBody` as
`{"contentType":"application/json","value":{...}}` with the chosen media type.
Single-format operations retain direct arguments. See the
[request media guide](docs/guides/request-media.md) for multipart, binary, XML
and sequence limits.

Modern MCP clients receive structured JSON scalars, arrays and objects with
a text fallback for older clients. See [response media](docs/guides/response-media.md)
for XML and bounded stream handling.

## Development

For repository-local workflows, use the repo docs directly:

- source and local workflows: [Local Workflows](https://nihal1294.github.io/openapi-to-mcp/guides/local-workflows/)
- contribution guide: [Contributing](https://github.com/nihal1294/openapi-to-mcp/blob/master/CONTRIBUTING.md)

## License

Apache License 2.0. See [LICENSE](https://github.com/nihal1294/openapi-to-mcp/blob/master/LICENSE).
