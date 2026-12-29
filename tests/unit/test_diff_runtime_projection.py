"""Policy-aware diff compares runtime projections without exposing values."""

from copy import deepcopy
from pathlib import Path

from openapi_to_mcp.diff import DiffAnalyzer
from openapi_to_mcp.policy.models import PolicyConfig, SelectorSet


def _document() -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "Test", "version": "1"},
        "servers": [{"url": "https://before.example/private"}],
        "paths": {
            "/visible": {
                "post": {
                    "operationId": "visible",
                    "requestBody": {
                        "content": {"application/json": {"schema": {"type": "string"}}}
                    },
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {"schema": {"type": "object"}}
                            },
                        }
                    },
                }
            },
            "/hidden": {
                "get": {
                    "operationId": "hidden",
                    "responses": {"200": {"description": "OK"}},
                }
            },
        },
    }


def test_runtime_changes_report_fields_without_values_or_excluded_operations() -> None:
    before = _document()
    after = deepcopy(before)
    after["servers"] = [{"url": "https://internal.example/confidential"}]
    operation = after["paths"]["/visible"]["post"]
    operation["requestBody"]["content"] = {"text/plain": {"schema": {"type": "string"}}}
    after["paths"]["/hidden"]["get"]["servers"] = [
        {"url": "https://hidden.example/secret"}
    ]
    policy = PolicyConfig(
        source_path=Path("policy.yaml"),
        include=SelectorSet(names=frozenset({"visible"})),
    )
    report = DiffAnalyzer(before, after).analyze(
        "before",
        "after",
        before_options={"policy": policy},
        after_options={"policy": policy},
    )
    changes = [change for change in report.changes if change.code == "runtime_changed"]
    assert len(changes) == 1
    assert {"server", "requestBody"}.issubset(changes[0].details["fields"])
    assert changes[0].impact == "review"
    serialized = str(report.to_dict("review"))
    for secret in ("internal.example", "confidential", "hidden.example", "/hidden"):
        assert secret not in serialized


def test_unchanged_runtime_does_not_report_change() -> None:
    before = _document()
    assert not DiffAnalyzer(before, deepcopy(before)).analyze("before", "after").changes
