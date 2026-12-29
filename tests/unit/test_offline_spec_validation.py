"""Validation must not retrieve other documents on behalf of a specification."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader, validate_spec
from openapi_to_mcp.common.exceptions import SpecLoaderError

if TYPE_CHECKING:
    from pathlib import Path


def _document(reference: str, version: str) -> dict:
    return {
        "openapi": version,
        "info": {"title": "Documents", "version": "1"},
        "paths": {
            "/document": {
                "get": {
                    "parameters": [{"$ref": reference}],
                    "responses": {"204": {"description": "OK"}},
                }
            }
        },
        "components": {
            "parameters": {
                "Page": {
                    "name": "page",
                    "in": "query",
                    "schema": {"type": "integer"},
                }
            }
        },
    }


@pytest.mark.parametrize("version", ["3.0.4", "3.1.2", "3.2.1"])
@pytest.mark.parametrize(
    "reference",
    ["https://example.invalid/other.json#/Page", "file:///other.json#/Page"],
)
def test_validation_never_retrieves_external_documents(
    tmp_path: Path, version: str, reference: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_fetch(*args, **kwargs) -> None:
        pytest.fail("validation tried to retrieve an external reference")

    # Load the validator's bundled metaschema before monitoring URI access.
    validate_spec(_document("#/components/parameters/Page", version))
    monkeypatch.setattr("requests.sessions.Session.request", unexpected_fetch)
    monkeypatch.setattr("urllib.request.OpenerDirector.open", unexpected_fetch)
    path = tmp_path / "source.json"
    path.write_text(json.dumps(_document(reference, version)), encoding="utf-8")
    with pytest.raises(SpecLoaderError, match="Bundle external references"):
        SpecLoader(str(path)).load_and_validate()


def test_local_pointer_and_literal_reference_in_example(tmp_path: Path) -> None:
    spec = _document("#/components/parameters/Page", "3.2.1")
    spec["components"]["examples"] = {
        "Literal": {"value": {"$ref": "https://example.invalid/example"}}
    }
    path = tmp_path / "source.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    assert SpecLoader(str(path)).load_and_validate() == spec


@pytest.mark.parametrize(
    ("version", "dialect"),
    [
        ("3.1.2", "https://spec.openapis.org/oas/3.1/dialect/2024-11-10"),
        ("3.2.1", "https://spec.openapis.org/oas/3.2/dialect/2025-09-17"),
        ("3.2.1", "https://spec.openapis.org/oas/3.2/dialect/2026-02-26"),
    ],
)
@pytest.mark.parametrize("on_schema", [True, False])
def test_explicit_oas_dialects_preserve_input(
    version: str, dialect: str, tmp_path: Path, *, on_schema: bool
) -> None:
    spec = _document("#/components/parameters/Page", version)
    if on_schema:
        spec["components"]["parameters"]["Page"]["schema"]["$schema"] = dialect
    else:
        spec["jsonSchemaDialect"] = dialect
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    assert SpecLoader(str(source)).load_and_validate() == spec
