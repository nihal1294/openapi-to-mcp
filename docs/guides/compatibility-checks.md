# Compatibility checks

Run the executable compatibility matrix from the repository root:

```sh
.venv/bin/python -m tests.compatibility
```

The runner executes the referenced pytest cases once and writes one JSON report to stdout with each case key, standard source, role, scope, test nodes and observed status. Pytest progress goes to stderr. It requires Node and npm; the wire tests install dependencies and build temporary generated servers. A failed or uncollected test makes the command fail. Skipped tests are reported as `skipped`, and tests interrupted before execution as `not-run`. A normal full pytest run does not invoke the matrix runner.

Schema cases report `supported` when the generated schema accepts every listed valid example and rejects every listed invalid example. They report `unsupported` for omitted schemas or examples that do not meet that standard. For an advertised output schema, rejecting a valid response fails the test. The simple supported input/output cases and the OpenAPI 3.0 read-only response case also fail on loss of support or acceptance of their invalid examples. Other probes permit future restoration without requiring the current omission. Examples do not prove full equivalence. These schema cases exercise the mapper rather than the complete parser or wire server.

The machine-readable inventory is in `tests/compatibility/matrix.py`. It links to the versioned standards and includes these bounded cases:

| Standard | Role and scope | Evidence |
| --- | --- | --- |
| MCP 2026-07-28 | Generated TypeScript server; modern tool exchange on stdio and Streamable HTTP | `test_modern_wire` |
| MCP 2025-11-25 | Generated TypeScript server; legacy output on both transports | `test_output_schema_on_transport` |
| MCP 2025-03-26 and 2026-07-28 | Generated TypeScript server; legacy stdio and modern HTTP cancellation respectively | `test_stdio_cancellation_reaches_runtime`, `test_modern_http_cancellation_reaches_runtime` |
| OpenAPI 3.0.4, 3.1.2 and 3.2.1 | Generator; output objects, closed patterns, tuples, object counts and dependencies | Parameterized `test_output_compatibility` |
| OpenAPI 3.0.4 | Generator; request and response direction | `test_request_direction` and directional output cases |

OpenAPI 3.0 direction cases use `OAS30ReadValidator` for responses and `OAS30WriteValidator` for requests. The 3.1 control treats `writeOnly` as an annotation and still requires the property under ordinary JSON Schema validation. Optional capabilities without a configured adapter are **optional/not enabled**; requirements outside the inventory remain **unverified**. Client and authorization-server duties are separate roles and are not claimed for the generated server. This is not a complete protocol conformance report.
