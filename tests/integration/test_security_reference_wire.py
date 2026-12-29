"""Security-scheme references must survive bundling and reach the wire."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from openapi_to_mcp.common import MappingError
from openapi_to_mcp.mapping.security import operation_security_schemes
from tests.integration.basic_auth_support import run_auth_case

if TYPE_CHECKING:
    from pathlib import Path


def _spec() -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "Security refs", "version": "1"},
        "paths": {
            "/direct": {
                "get": {
                    "operationId": "direct",
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/chain": {
                "get": {
                    "operationId": "chain",
                    "security": [{"chain": []}, {"fallback": []}],
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/inline": {
                "get": {
                    "operationId": "inline",
                    "security": [{"inline": []}],
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/public": {
                "get": {
                    "operationId": "public",
                    "security": [],
                    "responses": {"200": {"description": "ok"}},
                }
            },
        },
        "security": [{"token": []}],
        "components": {
            "securitySchemes": {
                "token": {"$ref": "auth.json#/schemes/token"},
                "chain": {"$ref": "#/components/securitySchemes/token"},
                "fallback": {"type": "http", "scheme": "bearer"},
                "inline": {"type": "apiKey", "in": "header", "name": "X-Direct-Secret"},
            }
        },
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"$ref": "#/missing"},
        {"$ref": "https://example.invalid/scheme"},
        {"$ref": "#/components/securitySchemes/token"},
        {"$ref": "#/wrong"},
        {"$ref": 123},
    ],
)
def test_invalid_reference_fails_closed(bad: dict) -> None:
    spec = {"components": {"securitySchemes": {"token": bad}}, "wrong": []}
    with pytest.raises(MappingError, match="security scheme reference"):
        operation_security_schemes(spec, [{"token": []}])


@pytest.mark.parametrize(
    "target", [{"description": "not a scheme"}, {"type": "object"}]
)
def test_reference_to_non_scheme_is_rejected(target: dict) -> None:
    spec = {
        "components": {"securitySchemes": {"token": {"$ref": "#/wrong"}}},
        "wrong": target,
    }
    with pytest.raises(MappingError, match="does not resolve to a security scheme"):
        operation_security_schemes(spec, [{"token": []}])


def test_bundled_security_reference_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(_spec()), encoding="utf-8")
    (tmp_path / "auth.json").write_text(
        json.dumps(
            {
                "schemes": {
                    "token": {"type": "apiKey", "in": "header", "name": "X-Custom-Key"}
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    output = tmp_path / "generated"
    result = CliRunner().invoke(cli, ["generate", "-o", str(source), "-d", str(output)])
    assert result.exit_code == 0, result.output
    env_example = (output / ".env.example").read_text(encoding="utf-8")
    assert "AUTH_TOKEN_API_KEY=" in env_example
    assert "AUTH_CHAIN_API_KEY=" in env_example
    assert "AUTH_FALLBACK_TOKEN=" in env_example
    npm = shutil.which("npm")
    assert npm
    for args in (
        ["install", "--ignore-scripts", "--no-audit", "--no-fund"],
        ["run", "build"],
    ):
        build = subprocess.run(  # noqa: S603
            [npm, *args],
            cwd=output,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert build.returncode == 0, build.stdout + build.stderr
    secret = "private-reference-key"  # noqa: S105
    for case, expected in (
        (
            {"tool": "inline", "env": {"AUTH_INLINE_API_KEY": secret}},
            ("x-direct-secret", secret),
        ),
        (
            {"tool": "direct", "env": {"AUTH_TOKEN_API_KEY": secret}},
            ("x-custom-key", secret),
        ),
        (
            {
                "tool": "chain",
                "env": {
                    "AUTH_CHAIN_API_KEY": secret,
                    "AUTH_FALLBACK_TOKEN": "other-secret",
                },
            },
            ("x-custom-key", secret),
        ),
        (
            {"tool": "chain", "env": {"AUTH_FALLBACK_TOKEN": secret}},
            ("authorization", f"Bearer {secret}"),
        ),
    ):
        captured, logs = run_auth_case(output, case)
        assert not captured["result"].get("isError", False)
        assert len(captured["requests"]) == 1
        assert captured["requests"][0]["headers"][expected[0]] == expected[1]
        assert secret not in logs
        assert "other-secret" not in logs
    missing, missing_logs = run_auth_case(output, {"tool": "direct"})
    assert missing["result"].get("isError", False)
    assert missing["requests"] == []
    assert secret not in missing_logs
    public, _ = run_auth_case(output, {"tool": "public"})
    assert not public["result"].get("isError", False)
    assert "x-custom-key" not in public["requests"][0]["headers"]
    generated = (output / "src/runtime/generated.ts").read_text(encoding="utf-8")
    assert secret not in generated
    assert '"type": "apiKey"' in generated
    assert "auth.json" not in generated


def test_escaped_pointer_and_two_step_cycle() -> None:
    spec = {
        "components": {
            "securitySchemes": {
                "alias": {"$ref": "#/components/securitySchemes/a~1b~0c"},
                "a/b~c": {"type": "apiKey", "in": "header", "name": "X-Key"},
            }
        }
    }
    result = operation_security_schemes(spec, [{"alias": []}])
    assert result["alias"] == {"type": "apiKey", "in": "header", "name": "X-Key"}
    spec["components"]["securitySchemes"]["a/b~c"] = {
        "$ref": "#/components/securitySchemes/alias"
    }
    with pytest.raises(MappingError, match="Unresolvable security scheme reference"):
        operation_security_schemes(spec, [{"alias": []}])
