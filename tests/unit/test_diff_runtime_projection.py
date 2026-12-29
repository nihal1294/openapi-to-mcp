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
    assert changes[0].details["fields"] == ["server", "requestBody"]
    assert changes[0].impact == "review"
    serialized = str(report.to_dict("review"))
    for secret in ("internal.example", "confidential", "hidden.example", "/hidden"):
        assert secret not in serialized


def test_unchanged_runtime_does_not_report_change() -> None:
    before = _document()
    assert not DiffAnalyzer(before, deepcopy(before)).analyze("before", "after").changes


def test_relative_servers_use_each_http_document_as_base() -> None:
    before = _document()
    before["servers"] = [{"url": "/api"}]
    after = deepcopy(before)
    old_source = "https://old.example/openapi.json"
    new_source = "https://new.example/openapi.json"
    report = DiffAnalyzer(before, after).analyze(old_source, new_source)
    assert report.before_source == old_source
    assert report.after_source == new_source
    assert len(report.changes) == 2
    assert all(change.code == "runtime_changed" for change in report.changes)
    assert all(change.details == {"fields": ["server"]} for change in report.changes)
    assert all("old.example" not in str(change.to_dict()) for change in report.changes)
    assert all("new.example" not in str(change.to_dict()) for change in report.changes)


def test_local_labels_and_absolute_servers_keep_existing_behavior() -> None:
    before = _document()
    before["servers"] = [{"url": "/api"}]
    assert (
        not DiffAnalyzer(before, deepcopy(before))
        .analyze("old.yaml", "new.yaml")
        .changes
    )
    before["servers"] = [{"url": "https://service.example/api"}]
    assert (
        not DiffAnalyzer(before, deepcopy(before))
        .analyze("https://old.example/o.json", "https://new.example/o.json")
        .changes
    )


def test_explicit_document_bases_do_not_change_display_labels() -> None:
    before = _document()
    before["servers"] = [{"url": "/api"}]
    report = DiffAnalyzer(before, deepcopy(before)).analyze(
        "old label",
        "new label",
        before_options={"document_url": "https://old.example/o.json"},
        after_options={"document_url": "https://new.example/o.json"},
    )
    assert (report.before_source, report.after_source) == ("old label", "new label")
    assert len(report.changes) == 2
    assert all(change.details == {"fields": ["server"]} for change in report.changes)
