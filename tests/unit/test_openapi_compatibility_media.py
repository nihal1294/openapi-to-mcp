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
