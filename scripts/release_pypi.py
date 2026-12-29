"""Verify the original distribution hashes after PyPI publishes a release."""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from datetime import UTC
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from urllib.error import HTTPError

# Leave time for the tag, GitHub asset and label checks in the ten-minute job.
_BACKOFF_SECONDS = (2, 4, 8, 16, 32, 60)
_RETRY_WINDOW_SECONDS = 180
_REQUEST_TIMEOUT_SECONDS = 30
_RETRYABLE_STATUSES = {
    HTTPStatus.NOT_FOUND,
    HTTPStatus.TOO_MANY_REQUESTS,
    *range(500, 600),
}


def _retry_after(value: str | None) -> float:
    """Parse a Retry-After delay or HTTP date, ignoring invalid field values."""
    if not value:
        return 0
    value = value.strip()
    if re.fullmatch(r"[0-9]+", value):
        return float(value)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0, when.timestamp() - time.time())
    except ValueError, OverflowError, OSError:
        return 0


def _release_metadata(version: str) -> dict:
    """Allow the version endpoint to catch up with a successful upload."""
    url = f"https://pypi.org/pypi/openapi-to-mcp-cli/{version}/json"
    deadline = time.monotonic() + _RETRY_WINDOW_SECONDS
    retries = len(_BACKOFF_SECONDS)
    for attempt in range(retries + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            with urllib.request.urlopen(
                url, timeout=min(_REQUEST_TIMEOUT_SECONDS, remaining)
            ) as response:
                return json.load(response)
        except HTTPError as error:
            error.close()
            if error.code not in _RETRYABLE_STATUSES or attempt == retries:
                raise
            header = error.headers.get("Retry-After") if error.headers else None
            delay = max(_BACKOFF_SECONDS[attempt], _retry_after(header))
            if delay >= deadline - time.monotonic():
                raise
            sys.stderr.write(
                f"PyPI {version} metadata returned HTTP {error.code}. "
                f"Retry {attempt + 1}/{retries} in {delay:g}s.\n"
            )
            time.sleep(delay)
    raise TimeoutError(f"PyPI {version} verification exceeded the retry window.")


def verify_pypi(version: str, hashes: dict[str, str]) -> None:
    """Require exactly the files and SHA-256 digests from the release build."""
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid stable version.")
    files = _release_metadata(version)["urls"]
    actual = {item["filename"]: item["digests"]["sha256"] for item in files}
    if len(files) != len(actual) or actual != hashes:
        raise ValueError(
            "PyPI distributions do not match this run's original artifacts."
        )
