"""Verify diagnostic paths for unsupported effective parameters."""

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
    "parameter",
    [
        {"name": "q", "in": "query", "style": "matrix", "schema": {"type": "string"}},
        {
            "name": "q",
            "in": "query",
            "style": "deepObject",
            "explode": False,
            "schema": {"type": "object"},
        },
        {
            "name": "q",
            "in": "query",
            "schema": {"type": "object", "properties": {"nested": {"type": "array"}}},
        },
    ],
)
def test_unsupported_parameter_serialization_is_reported(parameter: dict) -> None:
    spec = spec_for({"application/json": {"schema": {"type": "object"}}})
    spec["paths"]["/test"]["post"]["parameters"] = [parameter]
    findings = openapi_operation_findings(spec, iter_operations(spec)[0])
    assert len(findings) == 1
    assert findings[0].field == "parameter"
    assert "parameters[0]" in findings[0].location


def test_resolved_parameter_shape_is_checked() -> None:
    spec = spec_for({"application/json": {"schema": {"type": "object"}}})
    spec["components"] = {
        "schemas": {
            "Nested": {"type": "object", "properties": {"v": {"type": "object"}}}
        }
    }
    spec["paths"]["/test"]["post"]["parameters"] = [
        {"name": "q", "in": "query", "schema": {"$ref": "#/components/schemas/Nested"}}
    ]
    findings = openapi_operation_findings(spec, iter_operations(spec)[0])
    assert "Nested parameter" in findings[0].guidance
