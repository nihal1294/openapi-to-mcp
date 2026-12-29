"""Doctor compatibility uses the same input planners as generation."""

from typing import Any

import pytest

from openapi_to_mcp.common.openapi_compatibility import openapi_operation_findings
from openapi_to_mcp.common.operations import iter_operations


def spec_for(content: dict[str, Any]) -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {"title": "test", "version": "1"},
        "paths": {
            "/test": {
                "post": {
                    "operationId": "test",
                    "requestBody": {"content": content},
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }


@pytest.mark.parametrize(
    ("media_type", "schema"),
    [
        ("application/json", {"type": "object"}),
        ("application/vnd.example+json", {"type": "object"}),
        ("application/octet-stream", {}),
        (
            "multipart/form-data",
            {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "additionalProperties": False,
            },
        ),
        ("application/xml", {"type": "string", "xml": {"name": "value"}}),
    ],
)
def test_supported_media_is_not_reported(media_type: str, schema: dict) -> None:
    spec = spec_for({media_type: {"schema": schema}})
    assert not openapi_operation_findings(
        spec, iter_operations(spec)[0], for_doctor=True
    )


def test_unsupported_alternate_media_is_reported() -> None:
    spec = spec_for(
        {
            "application/json": {"schema": {"type": "object"}},
            "application/unknown": {"schema": {"type": "string"}},
        }
    )
    findings = openapi_operation_findings(
        spec, iter_operations(spec)[0], for_doctor=True
    )
    assert len(findings) == 1
    assert findings[0].field == "requestBody"
    assert "application/unknown" in findings[0].guidance


def test_doctor_limits_media_findings_to_selected_operations(tmp_path) -> None:
    import json  # noqa: PLC0415

    from click.testing import CliRunner  # noqa: PLC0415

    from openapi_to_mcp.cli import cli  # noqa: PLC0415

    spec = spec_for({"application/json": {"schema": {"type": "object"}}})
    spec["servers"] = [{"url": "https://example.com"}]
    spec["paths"]["/excluded"] = {
        "post": {
            "operationId": "excluded",
            "requestBody": {
                "content": {"application/unknown": {"schema": {"type": "string"}}}
            },
            "responses": {"200": {"description": "OK"}},
        }
    }
    source = tmp_path / "openapi.json"
    source.write_text(json.dumps(spec))
    config = tmp_path / "mcpgen.yaml"
    config.write_text("tools:\n  exclude:\n    operations: [POST /excluded]\n")
    result = CliRunner().invoke(
        cli, ["doctor", "-o", str(source), "--config", str(config), "--format", "json"]
    )
    assert result.exit_code == 0, result.output
    assert "application/unknown" not in result.output
    all_operations = CliRunner().invoke(
        cli, ["doctor", "-o", str(source), "--format", "json"]
    )
    assert all_operations.exit_code == 3, all_operations.output
    assert "application/unknown" in all_operations.output
    assert "paths./excluded.post.requestBody" in all_operations.output
