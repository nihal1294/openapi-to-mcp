"""Doctor resolves the same bundled security schemes as the generator."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.cli import cli
from openapi_to_mcp.doctor import DoctorAnalyzer

if TYPE_CHECKING:
    from pathlib import Path


def _spec() -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "Doctor auth", "version": "1"},
        "servers": [{"url": "https://example.test"}],
        "paths": {
            "/item": {
                "get": {
                    "operationId": "getItem",
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
        "security": [{"bearer": [], "key": []}],
        "components": {
            "securitySchemes": {
                "bearer": {"$ref": "schemes.json#/bearer"},
                "key": {"$ref": "#/components/securitySchemes/keyAlias"},
                "keyAlias": {"$ref": "schemes.json#/key"},
            }
        },
    }


@pytest.mark.parametrize("conflict", [True, False])
@pytest.mark.parametrize("operation_level", [True, False])
def test_bundled_security_refs_are_diagnosed_from_resolved_schemes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    conflict: bool,
    operation_level: bool,
) -> None:
    source = tmp_path / "spec.json"
    document = _spec()
    if operation_level:
        document["paths"]["/item"]["get"]["security"] = document.pop("security")
    source.write_text(json.dumps(document), encoding="utf-8")
    schemes = {
        "bearer": {"type": "http", "scheme": "bearer"},
        "key": {
            "type": "apiKey",
            "in": "header",
            "name": "authorization" if conflict else "X-Key",
        },
    }
    (tmp_path / "schemes.json").write_text(json.dumps(schemes), encoding="utf-8")
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    issues = DoctorAnalyzer(spec).analyze(str(source)).issues
    assert not [
        i
        for i in issues
        if i.code
        in {
            "unsupported_security_scheme",
            "undefined_security_scheme",
            "invalid_security_scheme_reference",
        }
    ]
    conflicts = [i for i in issues if i.code == "conflicting_auth_headers"]
    assert len(conflicts) == int(conflict)
    if conflict:
        assert conflicts[0].location == (
            "paths./item.get.security" if operation_level else "security"
        )
        assert "bearer" in conflicts[0].message
        assert "key" in conflicts[0].message
    result = CliRunner().invoke(cli, ["doctor", "-o", str(source)])
    assert result.exit_code == (2 if conflict else 0), result.output


@pytest.mark.parametrize(
    "definition",
    [
        {"$ref": "#/missing"},
        {"$ref": "#/components/securitySchemes/bearer"},
        {"$ref": "https://example.invalid/scheme"},
        {"$ref": 123},
    ],
)
def test_malformed_security_refs_produce_diagnostic(definition: dict) -> None:
    spec = _spec()
    spec["security"] = [{"bearer": []}]
    spec["components"]["securitySchemes"]["bearer"] = definition
    issues = DoctorAnalyzer(spec).analyze("inline").issues
    invalid = [i for i in issues if i.code == "invalid_security_scheme_reference"]
    assert len(invalid) == 1
    assert invalid[0].severity == "error"
    assert invalid[0].location == "security"


def test_malformed_security_type_remains_a_diagnostic() -> None:
    spec = _spec()
    spec["security"] = [{"bearer": []}]
    spec["components"]["securitySchemes"]["bearer"] = {"type": {"unexpected": True}}
    issues = DoctorAnalyzer(spec).analyze("inline").issues
    assert any(i.code == "unsupported_security_scheme" for i in issues)
