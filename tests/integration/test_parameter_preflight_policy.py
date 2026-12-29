"""Resolved parameter and header failures respect operation selection."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from openapi_to_mcp.common.openapi_compatibility import openapi_operation_findings
from openapi_to_mcp.common.operations import iter_operations

if TYPE_CHECKING:
    from pathlib import Path


def _spec(*, headers: bool = False) -> dict:
    operation = {"operationId": "other", "responses": {"200": {"description": "OK"}}}
    if headers:
        operation["x-mcp-headers"] = {"missing": "X-Route"}
    else:
        operation["parameters"] = [
            {
                "name": "filter",
                "in": "query",
                "schema": {
                    "type": "object",
                    "properties": {"nested": {"$ref": "#/components/schemas/Nested"}},
                },
            }
        ]
    return {
        "openapi": "3.1.0",
        "servers": [{"url": "https://example.com"}],
        "info": {"title": "Policy", "version": "1"},
        "components": {
            "schemas": {
                "Nested": {"type": ["null", "array"], "items": {"type": "string"}}
            }
        },
        "paths": {
            "/ok": {
                "get": {
                    "operationId": "ok",
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/other": {"get": operation},
        },
    }


@pytest.mark.parametrize("headers", [False, True])
def test_excluded_invalid_operation_does_not_block_commands(
    tmp_path: Path, headers
) -> None:
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(_spec(headers=headers)), encoding="utf-8")
    policy = tmp_path / "policy.yaml"
    policy.write_text(
        'tools:\n  exclude:\n    operations: ["GET /other"]\n', encoding="utf-8"
    )
    runner = CliRunner()
    commands = (
        [
            "generate",
            "-o",
            str(source),
            "-d",
            str(tmp_path / "generated"),
            "--config",
            str(policy),
        ],
        ["preview", "-o", str(source), "--config", str(policy), "--format", "json"],
        [
            "diff",
            "-b",
            str(source),
            "-a",
            str(source),
            "--before-config",
            str(policy),
            "--after-config",
            str(policy),
            "--format",
            "json",
        ],
        ["doctor", "-o", str(source), "--config", str(policy), "--format", "json"],
    )
    for command in commands:
        result = runner.invoke(cli, command)
        assert result.exit_code == 0, result.output
    preview = runner.invoke(cli, commands[1])
    row = next(
        row
        for row in json.loads(preview.stdout)["operations"]
        if row["path"] == "/other"
    )
    assert row["status"] == (
        "mapped_then_excluded" if headers else "excluded_before_mapping"
    )


@pytest.mark.parametrize("headers", [False, True])
def test_selected_invalid_operation_still_fails(tmp_path: Path, headers) -> None:
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(_spec(headers=headers)), encoding="utf-8")
    policy = tmp_path / "policy.yaml"
    policy.write_text(
        'tools:\n  include:\n    operations: ["GET /other"]\n', encoding="utf-8"
    )
    runner = CliRunner()
    for command in (
        [
            "generate",
            "-o",
            str(source),
            "-d",
            str(tmp_path / "failed"),
            "--config",
            str(policy),
        ],
        ["preview", "-o", str(source), "--config", str(policy), "--format", "json"],
        [
            "diff",
            "-b",
            str(source),
            "-a",
            str(source),
            "--before-config",
            str(policy),
            "--after-config",
            str(policy),
            "--format",
            "json",
        ],
    ):
        result = runner.invoke(cli, command)
        assert result.exit_code != 0, result.output
    if not headers:
        result = runner.invoke(
            cli,
            ["doctor", "-o", str(source), "--config", str(policy), "--format", "json"],
        )
        assert result.exit_code == 3, result.output
        assert "Nested parameter values" in result.stdout


def test_recursive_reference_terminates() -> None:
    spec = _spec()
    spec["components"]["schemas"]["Nested"] = {
        "type": "object",
        "properties": {"next": {"$ref": "#/components/schemas/Nested"}},
    }
    ref = next(item for item in iter_operations(spec) if item.path == "/other")
    findings = openapi_operation_findings(spec, ref)
    assert any("Nested parameter" in finding.guidance for finding in findings)
