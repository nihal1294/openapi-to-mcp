"""Validate modular evidence registration without suppressing broken profiles."""

import json
from typing import TYPE_CHECKING

import pytest

from tests.compatibility import __main__ as runner
from tests.compatibility.registry_helpers import _row
from tests.compatibility.registry_profiles import load_profiles

if TYPE_CHECKING:
    from pathlib import Path


def _example(key: str) -> dict:
    return _row(
        key,
        "https://spec.openapis.org/oas/v3.2.1.html#schema-object",
        "generator",
        "example",
        "tests/test_example.py::test_example",
    )


def test_absent_and_ordered_profiles(tmp_path: Path) -> None:
    assert load_profiles(tmp_path / "absent", []) == []
    (tmp_path / "z.json").write_text(json.dumps([_example("z")]))
    (tmp_path / "a.json").write_text(json.dumps([_example("a")]))
    assert [row["key"] for row in load_profiles(tmp_path, [])] == ["a", "z"]


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        [],
        [{"key": "incomplete"}],
        [{**_example("bad"), "nodes": []}],
        [{**_example("bad"), "nodes": [" "]}],
        [{**_example("bad"), "nodes": ["::"]}],
        [{**_example("bad"), "nodes": ["tests/example.py::"]}],
        [{**_example("bad"), "nodes": ["test.py::test_a", "test.py::test_a"]}],
        [{**_example("bad"), "role": ""}],
        [{**_example("bad"), "extra": 1}],
    ],
)
def test_invalid_profiles_rejected(tmp_path: Path, value: object) -> None:
    (tmp_path / "bad.json").write_text(json.dumps(value))
    with pytest.raises(ValueError, match=r"compatibility|test node"):
        load_profiles(tmp_path, [])


def test_duplicate_keys_rejected_across_sources(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_text(json.dumps([_example("same")]))
    with pytest.raises(ValueError, match="duplicate compatibility row key"):
        load_profiles(tmp_path, [_example("same")])
    (tmp_path / "b.json").write_text(json.dumps([_example("same")]))
    with pytest.raises(ValueError, match="duplicate compatibility row key"):
        load_profiles(tmp_path, [])


def test_broken_json_and_duplicate_fields_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    for data in ("[", '[{"key":"a","key":"b"}]'):
        path.write_text(data)
        with pytest.raises(ValueError, match="invalid compatibility profile"):
            load_profiles(tmp_path, [])


def test_registered_missing_node_fails_runner(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr(runner, "MATRIX", [_example("missing")])
    monkeypatch.setattr(runner.pytest, "main", lambda *_args, **_kwargs: 0)
    assert runner.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report[0]["status"] == "not-collected"
    assert report[0]["node_statuses"] == {
        "tests/test_example.py::test_example": "not-collected"
    }
