"""PyPI publication verification during release finalization."""

from __future__ import annotations

import io
import json
import time
import urllib.request
from email.message import Message
from urllib.error import HTTPError

import pytest

from scripts import release_automation as automation
from scripts import release_pypi
from tests.unit.test_release_automation import _finalizer_api
from tests.unit.test_release_metadata import MERGE, REPO, release_pr

URL = "https://pypi.org/pypi/openapi-to-mcp-cli/0.18.0/json"
HASHES = {"project.whl": "a" * 64, "project.tar.gz": "b" * 64}


def _response(hashes: dict[str, str]) -> io.BytesIO:
    files = [
        {"filename": name, "digests": {"sha256": digest}}
        for name, digest in hashes.items()
    ]
    return io.BytesIO(json.dumps({"urls": files}).encode())


def _error(status: int, retry_after: str | None = None) -> HTTPError:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError(URL, status, "PyPI", headers, io.BytesIO())


@pytest.fixture
def pauses(monkeypatch) -> list[float]:
    delays = []
    monkeypatch.setattr(time, "sleep", delays.append)
    return delays


def test_pypi_visibility_lag_retries_only_metadata_lookup(mocker, pauses) -> None:
    errors = [_error(404), _error(404)]
    fetch = mocker.patch.object(
        urllib.request, "urlopen", side_effect=[*errors, _response(HASHES)]
    )
    automation.verify_pypi("0.18.0", HASHES)
    assert pauses == [2, 4]
    assert fetch.call_count == 3
    assert all(call.args == (URL,) for call in fetch.call_args_list)
    assert all(error.closed for error in errors)


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_temporary_http_failure_respects_retry_after(mocker, pauses, status) -> None:
    mocker.patch.object(
        urllib.request, "urlopen", side_effect=[_error(status, "12"), _response(HASHES)]
    )
    automation.verify_pypi("0.18.0", HASHES)
    assert pauses == [12]


def test_exhaustion_leaves_release_pending(
    mocker, monkeypatch, tmp_path, pauses
) -> None:
    changes = []
    pr = release_pr()
    pr["labels"] = [{"name": "autorelease: pending"}]
    monkeypatch.setattr(automation, "api", _finalizer_api(pr, changes))
    monkeypatch.setattr(automation, "artifact_hashes", lambda _: HASHES)
    fetch = mocker.patch.object(
        urllib.request, "urlopen", side_effect=[_error(404) for _ in range(7)]
    )
    with pytest.raises(HTTPError) as exc:
        automation.finalize(REPO, 7, MERGE, "0.18.0", tmp_path)
    assert exc.value.code == 404
    assert pauses == [2, 4, 8, 16, 32, 60]
    assert fetch.call_count == 7
    assert changes == []


@pytest.mark.parametrize("status", [400, 401, 403, 410])
def test_permanent_http_errors_fail_immediately(mocker, pauses, status) -> None:
    fetch = mocker.patch.object(urllib.request, "urlopen", side_effect=_error(status))
    with pytest.raises(HTTPError) as exc:
        automation.verify_pypi("0.18.0", HASHES)
    assert exc.value.code == status
    fetch.assert_called_once()
    assert not pauses


@pytest.mark.parametrize(
    "files",
    [
        {"project.whl": HASHES["project.whl"]},
        {**HASHES, "other.whl": "c" * 64},
        {**HASHES, "project.whl": "c" * 64},
    ],
)
def test_distribution_mismatch_is_final(mocker, pauses, files) -> None:
    fetch = mocker.patch.object(
        urllib.request, "urlopen", side_effect=[_response(files), _response(HASHES)]
    )
    with pytest.raises(ValueError, match="original artifacts"):
        automation.verify_pypi("0.18.0", HASHES)
    fetch.assert_called_once()
    assert not pauses


@pytest.mark.parametrize(
    ("header", "delay"),
    [
        ("Thu, 01 Jan 1970 00:00:15 GMT", 15),
        ("Thu, 01 Jan 1970 00:00:00 GMT", 2),
        ("1", 2),
        ("-1", 2),
        ("not a valid date", 2),
    ],
)
def test_retry_after_is_a_minimum(mocker, pauses, header, delay) -> None:
    mocker.patch.object(time, "time", return_value=0)
    mocker.patch.object(
        urllib.request, "urlopen", side_effect=[_error(503, header), _response(HASHES)]
    )
    automation.verify_pypi("0.18.0", HASHES)
    assert pauses == [delay]


def test_retry_deadline_includes_request_time(mocker) -> None:
    clock = mocker.patch.object(release_pypi, "time")
    clock.monotonic.side_effect = [0, 0, 20, 165, 170]
    fetch = mocker.patch.object(
        urllib.request, "urlopen", side_effect=[_error(429, "145"), _error(503, "11")]
    )
    with pytest.raises(HTTPError) as exc:
        automation.verify_pypi("0.18.0", HASHES)
    assert exc.value.code == 503
    clock.sleep.assert_called_once_with(145)
    assert [call.kwargs["timeout"] for call in fetch.call_args_list] == [30, 15]


def test_no_request_after_oversleep(mocker) -> None:
    clock = mocker.patch.object(release_pypi, "time")
    clock.monotonic.side_effect = [0, 0, 0, 181]
    fetch = mocker.patch.object(urllib.request, "urlopen", side_effect=_error(404))
    with pytest.raises(TimeoutError, match="retry window"):
        automation.verify_pypi("0.18.0", HASHES)
    fetch.assert_called_once()


def test_duplicate_filename_cannot_hide_a_wrong_digest(mocker, pauses) -> None:
    data = json.loads(_response(HASHES).getvalue())
    data["urls"].insert(0, {"filename": "project.whl", "digests": {"sha256": "bad"}})
    fetch = mocker.patch.object(
        urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(data).encode())
    )
    with pytest.raises(ValueError, match="original artifacts"):
        automation.verify_pypi("0.18.0", HASHES)
    fetch.assert_called_once()
    assert not pauses


def test_malformed_metadata_is_not_retried(mocker, pauses) -> None:
    fetch = mocker.patch.object(
        urllib.request, "urlopen", return_value=io.BytesIO(b"{")
    )
    with pytest.raises(json.JSONDecodeError):
        automation.verify_pypi("0.18.0", HASHES)
    fetch.assert_called_once()
    assert not pauses


def test_finalizer_updates_labels_once_after_recovery(
    mocker, monkeypatch, tmp_path, pauses
) -> None:
    changes = []
    pr = release_pr()
    pr["labels"] = [{"name": "autorelease: pending"}]
    hashes = {"project.whl": "abc"}
    monkeypatch.setattr(automation, "api", _finalizer_api(pr, changes))
    monkeypatch.setattr(automation, "artifact_hashes", lambda _: hashes)
    fetch = mocker.patch.object(
        urllib.request, "urlopen", side_effect=[_error(404), _response(hashes)]
    )
    automation.finalize(REPO, 7, MERGE, "0.18.0", tmp_path)
    assert pauses == [2]
    assert fetch.call_count == 2
    assert [entry[1] for entry in changes] == ["POST", "DELETE"]
    assert changes[0][2] == {"labels": ["autorelease: tagged"]}
