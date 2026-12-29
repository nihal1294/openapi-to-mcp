"""Versioned requirement references and their executable case nodes."""

from tests.compatibility.cases import CASES

MCP = "https://modelcontextprotocol.io/specification/"
OAS = "https://spec.openapis.org/oas/v"
BASE = "tests/compatibility/test_baseline.py::"


def _row(key: str, source: str, role: str, scope: str, node: str) -> dict:
    return {"key": key, "source": source, "role": role, "scope": scope, "nodes": [node]}


MATRIX = [
    _row(
        "modern-tools",
        MCP + "2026-07-28/server/tools",
        "generated server",
        "modern tool exchange, stdio and HTTP",
        "tests/integration/test_modern_protocol.py::test_modern_wire",
    ),
    _row(
        "legacy-tools",
        MCP + "2025-11-25/server/tools",
        "generated server",
        "legacy output, stdio and HTTP",
        "tests/integration/test_output_schema_transports.py::test_output_schema_on_transport",
    ),
    _row(
        "legacy-cancellation",
        MCP + "2025-03-26/basic/utilities/cancellation",
        "generated server",
        "legacy stdio",
        "tests/integration/test_cancellation.py::test_stdio_cancellation_reaches_runtime",
    ),
    _row(
        "modern-cancellation",
        MCP + "2026-07-28/basic/utilities/cancellation",
        "generated server",
        "modern HTTP",
        "tests/integration/test_cancellation.py::test_modern_http_cancellation_reaches_runtime",
    ),
    *[
        _row(
            name,
            OAS + version + ".html#schema-object",
            "generator",
            "response schema examples",
            BASE + f"test_output_compatibility[{name}]",
        )
        for name, version, *_ in CASES
    ],
    _row(
        "request-direction",
        OAS + "3.0.4.html#schema-object",
        "generator",
        "request direction examples",
        BASE + "test_request_direction",
    ),
    _row(
        "simple-request",
        OAS + "3.0.4.html#schema-object",
        "generator",
        "required object request examples",
        BASE + "test_simple_request",
    ),
]
