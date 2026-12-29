"""The inventory must not hide a failing or unexecuted linked test."""

from tests.compatibility.__main__ import Results, report_rows
from tests.compatibility.matrix import MATRIX


def test_independent_node_statuses() -> None:
    results = Results()
    results.collected = {"first", "second", "third"}
    results.outcomes = {"first": ["supported"], "second": ["failed"]}
    rows = report_rows(
        results, [{"nodes": ["first", "second", "third", "absent"]}, {"nodes": []}]
    )
    assert rows[0]["node_statuses"] == {
        "first": "supported",
        "second": "failed",
        "third": "not-run",
        "absent": "not-collected",
    }
    assert rows[0]["status"] == "failed"
    assert rows[1]["status"] == "unverified"


def test_inventory_has_unique_keys_and_evidence_metadata() -> None:
    keys = [row["key"] for row in MATRIX]
    assert len(keys) == len(set(keys))
    assert all(
        row[field]
        for row in MATRIX
        for field in (
            "source",
            "revision",
            "role",
            "scope",
            "component",
            "requirement_level",
            "applicability",
            "reason",
        )
    )
