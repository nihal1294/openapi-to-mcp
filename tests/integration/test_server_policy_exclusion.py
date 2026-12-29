"""Excluded operations do not fail on an unused server declaration."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from openapi_to_mcp.commands.generation_models import GenerationBehavior
from openapi_to_mcp.common.exceptions import MappingError
from openapi_to_mcp.mapping.preparation import prepare_tools
from openapi_to_mcp.policy import load_policy_config

if TYPE_CHECKING:
    from pathlib import Path


def _spec() -> dict:
    return {
        "openapi": "3.0.3",
        "info": {"title": "Servers", "version": "1"},
        "paths": {
            "/ok": {
                "get": {
                    "operationId": "ok",
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/other": {
                "servers": [{"url": "https://example.com/api?ignored=true"}],
                "get": {
                    "operationId": "other",
                    "responses": {"200": {"description": "OK"}},
                },
            },
        },
    }


@pytest.mark.parametrize("selector", ['operations: ["GET /other"]', "names: [other]"])
def test_excluded_server_in_generation_preview_diff_and_trace(
    tmp_path: Path, selector: str
) -> None:
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(_spec()), encoding="utf-8")
    policy = tmp_path / "policy.yaml"
    policy.write_text(f"tools:\n  exclude:\n    {selector}\n", encoding="utf-8")
    runner = CliRunner()
    output = tmp_path / "generated"
    generated = runner.invoke(
        cli, ["generate", "-o", str(source), "-d", str(output), "--config", str(policy)]
    )
    assert generated.exit_code == 0, generated.output
    preview = runner.invoke(
        cli, ["preview", "-o", str(source), "--config", str(policy), "--format", "json"]
    )
    assert preview.exit_code == 0, preview.output
    report = json.loads(preview.stdout)
    assert [tool["name"] for tool in report["tools"]] == ["ok"]
    row = next(row for row in report["operations"] if row["path"] == "/other")
    assert row["status"] == "mapped_then_excluded"
    assert any(
        decision["kind"] == "selection" and decision["selected"] is False
        for decision in row["decisions"]
    )
    diff = runner.invoke(
        cli,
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
    )
    assert diff.exit_code == 0, diff.output
    assert json.loads(diff.stdout)["changes"] == []


def test_selected_invalid_server_still_fails(tmp_path: Path) -> None:
    policy = tmp_path / "policy.yaml"
    policy.write_text(
        'tools:\n  include:\n    operations: ["GET /other"]\n', encoding="utf-8"
    )
    with pytest.raises(MappingError, match=r"[Ss]erver"):
        prepare_tools(
            _spec(),
            behavior=GenerationBehavior(
                tool_grouping="none",
                telemetry="off",
                strict=True,
                runtime_validation="input",
                on_mapping_error=None,
                on_schema_error=None,
            ),
            policy=load_policy_config(str(policy)),
        )
    source = tmp_path / "spec.json"
    source.write_text(json.dumps(_spec()), encoding="utf-8")
    runner = CliRunner()
    commands = (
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
    )
    for command in commands:
        result = runner.invoke(cli, command)
        assert result.exit_code != 0, result.output
