# Compatibility checks

Run the executable compatibility matrix from the repository root:

```sh
.venv/bin/python -m tests.compatibility
```

The base register runs the evidence included in the checkout. Feature packages can add JSON files under `tests/compatibility/profiles/`; the runner loads them in filename order and runs every linked test. Each profile is a nonempty array of complete inventory rows, including nonempty `nodes`. Invalid data and duplicate row keys are errors. A registered test that cannot be collected makes the command fail; missing profiles do not establish support or absence of a feature.

The runner executes the referenced pytest cases once and writes one JSON report to stdout with each case key, standard source, role, scope, test nodes and observed status. Pytest progress goes to stderr. It requires Node and npm; the wire tests install dependencies and build temporary generated servers. A failed or uncollected test makes the command fail. Skipped tests are reported as `skipped`, and tests interrupted before execution as `not-run`. A normal full pytest run does not invoke the matrix runner.

Schema cases report `supported` when the generated schema accepts every listed valid example and rejects every listed invalid example. They report `unsupported` for omitted schemas or examples that do not meet that standard. For an advertised output schema, rejecting a valid response fails the test. The simple supported input/output cases and the OpenAPI 3.0 read-only response case also fail on loss of support or acceptance of their invalid examples. Other probes permit future restoration without requiring the current omission. Examples do not prove full equivalence. These schema cases exercise the mapper rather than the complete parser or wire server.

The machine-readable inventory is exposed by `tests/compatibility/matrix.py`; its entries are organized in the adjacent `registry_*.py` modules. It links to the versioned standards and includes these bounded cases:

| Standard | Role and scope | Evidence |
| --- | --- | --- |
| MCP 2026-07-28 | Generated TypeScript server; modern tool exchange on stdio and Streamable HTTP | `test_modern_wire` |
| MCP 2025-11-25 | Generated TypeScript server; legacy output on both transports | `test_output_schema_on_transport` |
| MCP 2025-03-26 and 2026-07-28 | Generated TypeScript server; legacy stdio and modern HTTP cancellation respectively | `test_stdio_cancellation_reaches_runtime`, `test_modern_http_cancellation_reaches_runtime` |
| OpenAPI 3.0.4, 3.1.2 and 3.2.1 | Generator; output objects, closed patterns, tuples, object counts and dependencies | Parameterized `test_output_compatibility` |
| OpenAPI 3.0.4 | Generator; request and response direction | `test_request_direction` and directional output cases |

OpenAPI 3.0 direction cases use `OAS30ReadValidator` for responses and `OAS30WriteValidator` for requests. The 3.1 control treats `writeOnly` as an annotation and still requires the property under ordinary JSON Schema validation. Optional capabilities without a configured adapter are **optional/not enabled**; requirements outside the inventory remain **unverified**. Client and authorization-server duties are separate roles and are not claimed for the generated server. This is not a complete protocol conformance report.

## Reading the inventory

Each row records its revision and source, role, component, applicability and reason, scope, and requirement-level classification. Field and feature entries are an index to the source, not a statement that the field itself is a MUST: the applicable normative language depends on the particular rule and context. Rows with no linked test are `unverified`; they do not infer support from nearby examples. Some fields have both an unverified field entry and a narrower example entry: a passing example does not certify the whole field. The inventory includes selected MCP capabilities and OpenAPI schema, reference, parameter, media, encoding and serialization fields; it is not an exhaustive clause inventory.

`node_statuses` reports every linked pytest selection independently. The aggregate status prioritizes failures, missing collection, incomplete execution, skips, then unsupported observations; only all-supported nodes produce `supported`. Parameterized selections aggregate their individual test cases in the same way. A missing or unrun linked test makes the runner exit unsuccessfully. Unverified inventory entries do not run a test and do not by themselves fail the command. Passing results cover only the listed examples and cannot establish complete standards conformance.

When included, the tuple input and output examples exercise `prefixItems` with `items: false`, including an extra-item rejection. The 3.1 write-only output control uses ordinary JSON Schema semantics: the annotation does not remove the `required` constraint.

When their feature profiles are present, the expanded wire entries cover configured resource, prompt and completion catalogs, progress and interactive tool requests, tuple validation, request and response media, multipart bodies, and selected parameter serialization bytes. Catalog tests use legacy initialization; they do not establish modern discovery behavior. The subscription entry covers publisher isolation and an HTTP subscription example that checks acknowledgement, its requested filter, one tool-list change and reader cancellation. It does not cover all filter combinations or post-cancellation delivery races. Recursive schemas, local reference provenance, modern JSON and bounded streams, HTTP interaction and logging, mirrored tool headers, and public-SDK content constructors also have scoped entries. OpenAPI appendix entries without corresponding examples remain unverified. Exact capability-declaration requirements are linked to the applicable MCP revision; a passing example is evidence for its stated scope only.

Additional cases cover finite sequence requests, single-resource dynamic
references, mutable tool snapshots and client cache hints. Passing a specific
case does not change the status of the broader inventory row.
