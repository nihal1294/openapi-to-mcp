"""Load versioned evidence profiles without treating missing tests as support."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

FIELDS = frozenset(
    {
        "key",
        "source",
        "revision",
        "role",
        "scope",
        "component",
        "requirement_level",
        "applicability",
        "reason",
        "nodes",
    }
)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def load_profiles(directory: Path, baseline: list[dict]) -> list[dict]:
    """Read complete rows in filename order, rejecting invalid or duplicate entries."""
    keys = {row["key"] for row in baseline}
    if len(keys) != len(baseline):
        raise ValueError("duplicate baseline row key")
    if not directory.exists():
        return []
    if not directory.is_dir():
        raise ValueError(f"profile path is not a directory: {directory}")
    rows = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(
                path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
            )
        except (OSError, UnicodeError, ValueError) as exc:
            raise ValueError(f"invalid compatibility profile {path}: {exc}") from exc
        if not isinstance(data, list) or not data:
            raise ValueError(
                f"compatibility profile must contain a nonempty array: {path}"
            )
        for row in data:
            _validate_row(row, path, keys)
            keys.add(row["key"])
            rows.append(row)
    return rows


def _validate_row(row: Any, path: Path, keys: set[str]) -> None:
    if not isinstance(row, dict) or row.keys() != FIELDS:
        raise ValueError(f"invalid compatibility row fields in {path}")
    if any(
        not isinstance(row[field], str) or not row[field].strip()
        for field in FIELDS - {"nodes"}
    ):
        raise ValueError(f"invalid compatibility row text in {path}")
    nodes = row["nodes"]
    if (
        not isinstance(nodes, list)
        or not nodes
        or any(
            not isinstance(node, str)
            or node != node.strip()
            or "::" not in node
            or any(not part.strip() for part in node.split("::"))
            for node in nodes
        )
    ):
        raise ValueError(f"invalid or empty test nodes in {path}")
    if len(set(nodes)) != len(nodes):
        raise ValueError(f"duplicate test node in {path}")
    if row["key"] in keys:
        raise ValueError(f"duplicate compatibility row key {row['key']!r} in {path}")
