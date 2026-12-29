"""Unverified MCP capability index."""

from tests.compatibility.registry_helpers import MCP, _inventory

MATRIX: list[dict] = []

for feature, path in {
    "tools": "server/tools",
    "resources": "server/resources",
    "resource-templates": "server/resources",
    "prompts": "server/prompts",
    "completion": "server/utilities/completion",
    "logging": "server/utilities/logging",
    "subscriptions": "basic/patterns/subscriptions",
    "progress": "basic/patterns/progress",
    "cancellation": "basic/patterns/cancellation",
    "authorization": "basic/authorization",
    "lifecycle": "basic/versioning",
    "pagination": "server/utilities/pagination",
}.items():
    MATRIX.append(
        _inventory(
            "mcp-" + feature,
            MCP + "2026-07-28/" + path,
            "2026-07-28",
            "generated server and configured adapters",
            feature,
            role="generated server",
            reason="Applicable when the corresponding capability or protocol condition is enabled; behavior has not been established by this row.",
        )
    )
