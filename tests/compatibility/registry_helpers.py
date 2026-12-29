"""Shared row constructors for the scoped compatibility register."""

MCP = "https://modelcontextprotocol.io/specification/"
OAS = "https://spec.openapis.org/oas/v"
BASE = "tests/compatibility/test_baseline.py::"


def _row(key: str, source: str, role: str, scope: str, node: str) -> dict:
    return {
        "key": key,
        "source": source,
        "revision": source.rsplit("/specification/", maxsplit=1)[-1].split(
            "/", maxsplit=1
        )[0]
        if "/specification/" in source
        else source.rsplit("/v", maxsplit=1)[-1].split(".html", maxsplit=1)[0],
        "role": role,
        "scope": scope,
        "component": "generated TypeScript server"
        if role == "generated server"
        else "schema mapper",
        "requirement_level": "scoped example",
        "applicability": "applicable",
        "reason": "Applicable to the specified generated-tool scenario.",
        "nodes": [node],
    }


def _inventory(  # noqa: PLR0913
    key: str,
    source: str,
    revision: str,
    component: str,
    scope: str,
    *,
    role: str = "generator",
    applicability: str = "applicable",
    reason: str = "Applicable when this construct is used.",
) -> dict:
    return {
        "key": key,
        "source": source,
        "revision": revision,
        "role": role,
        "scope": scope,
        "component": component,
        "requirement_level": "field or feature; see source",
        "applicability": applicability,
        "reason": reason,
        "nodes": [],
    }


def _evidence(  # noqa: PLR0913, PLR0917
    key: str,
    source: str,
    role: str,
    scope: str,
    node: str,
    requirement: str,
    precondition: str,
) -> dict:
    row = _row(key, source, role, scope, node)
    row.update(requirement_level=requirement, reason=precondition)
    return row
