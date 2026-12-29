"""Run the compatibility matrix and report actual test outcomes as JSON."""

import json
import sys
from contextlib import redirect_stdout

import pytest

from tests.compatibility.matrix import MATRIX


class Results:
    """Collect pytest outcomes for each selected node, including setup skips."""

    def __init__(self) -> None:
        self.collected: set[str] = set()
        self.outcomes: dict[str, list[str]] = {}

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.collected = {item.nodeid for item in session.items}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.failed:
            status = "failed"
        elif report.skipped:
            status = "skipped"
        elif report.when == "call":
            status = dict(report.user_properties).get(
                "compatibility_status", "supported"
            )
        else:
            return
        self.outcomes.setdefault(report.nodeid, []).append(status)

    def status(self, node: str) -> str:
        selected = [
            item
            for item in self.collected
            if item == node or item.startswith(node + "[")
        ]
        if not selected:
            return "not-collected"
        outcomes = [
            status for item in selected for status in self.outcomes.get(item, [])
        ]
        for status in ("failed", "skipped", "unsupported"):
            if status in outcomes:
                return status
        if len(outcomes) < len(selected):
            return "not-run"
        return "supported"


def report_rows(results: Results, matrix: list[dict]) -> list[dict]:
    """Return independent outcomes for every referenced test node."""
    rows = []
    for row in matrix:
        node_statuses = {node: results.status(node) for node in row["nodes"]}
        statuses = set(node_statuses.values())
        if not statuses:
            status = "unverified"
        else:
            status = next(
                (
                    value
                    for value in (
                        "failed",
                        "not-collected",
                        "not-run",
                        "skipped",
                        "unsupported",
                    )
                    if value in statuses
                ),
                "supported",
            )
        rows.append({**row, "node_statuses": node_statuses, "status": status})
    return rows


def main() -> int:
    """Run every referenced node once and emit the scoped results."""
    results = Results()
    nodes = sorted({node for row in MATRIX for node in row["nodes"]})
    with redirect_stdout(sys.stderr):
        code = pytest.main(["-o", "addopts=", "-q", *nodes], plugins=[results])
    rows = report_rows(results, MATRIX)
    print(json.dumps(rows, indent=2))  # noqa: T201
    incomplete = any(row["status"] in {"not-collected", "not-run"} for row in rows)
    return int(code) or int(incomplete)


if __name__ == "__main__":
    sys.exit(main())
