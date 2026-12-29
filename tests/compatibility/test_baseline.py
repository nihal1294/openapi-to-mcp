"""Executable, bounded compatibility observations for generated tools."""

from __future__ import annotations

from typing import Any

import pytest
from jsonschema import Draft202012Validator
from openapi_schema_validator import OAS30ReadValidator, OAS30WriteValidator

from openapi_to_mcp.mapping.mapper import Mapper
from tests.compatibility.cases import CASES


def _tool(version: str, schema: dict[str, Any]) -> dict[str, Any]:
    spec = {
        "openapi": version,
        "info": {"title": "Response compatibility", "version": "1"},
        "paths": {
            "/item": {
                "get": {
                    "operationId": "item",
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {"application/json": {"schema": schema}},
                        }
                    },
                }
            }
        },
    }
    return Mapper(spec=spec).map_tools()[0]


@pytest.mark.parametrize(
    ("name", "version", "schema", "valid", "invalid"),
    CASES,
    ids=[case[0] for case in CASES],
)
def test_output_compatibility(  # noqa: PLR0913, PLR0917
    name: str,
    version: str,
    schema: dict[str, Any],
    valid: list[Any],
    invalid: list[Any],
    record_property: Any,
) -> None:
    source = (
        OAS30ReadValidator if version.startswith("3.0.") else Draft202012Validator
    )(schema)
    assert all(source.is_valid(value) for value in valid)
    assert all(not source.is_valid(value) for value in invalid)
    output = _tool(version, schema).get("outputSchema")
    if output is None:
        status = "unsupported"
    else:
        validator = Draft202012Validator(output)
        # An advertised output schema must accept every documented valid response.
        assert all(validator.is_valid(value) for value in valid), name
        status = (
            "supported"
            if all(not validator.is_valid(value) for value in invalid)
            else "unsupported"
        )
    if name in {
        "object-30",
        "object-31",
        "read-only-response",
        "tuple",
        "annotation-control-31",
    }:
        assert status == "supported", name
    record_property("compatibility_status", status)
    print(f"\n{name}: {status} (output schema {'present' if output else 'omitted'})")  # noqa: T201


def test_request_direction(record_property: Any) -> None:
    schema = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "readOnly": True},
            "secret": {"type": "string", "writeOnly": True},
        },
        "required": ["id", "secret"],
    }
    spec = {
        "openapi": "3.0.4",
        "info": {"title": "Request direction", "version": "1"},
        "paths": {
            "/item": {
                "post": {
                    "operationId": "createItem",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": schema}},
                    },
                    "responses": {"204": {"description": "Created"}},
                }
            }
        },
    }
    assert OAS30WriteValidator(schema).is_valid({"secret": "ok"})
    assert not OAS30WriteValidator(schema).is_valid({"secret": 7})
    tool = Mapper(spec=spec).map_tools()[0]
    validator = Draft202012Validator(tool["inputSchema"])
    # Request wrapping is itself part of the generated tool's contract.
    valid = {"requestBody": {"secret": "ok"}}
    invalid = {"requestBody": {"secret": 7}}
    status = (
        "supported"
        if validator.is_valid(valid) and not validator.is_valid(invalid)
        else "unsupported"
    )
    record_property("compatibility_status", status)
    print(f"\nrequest-direction: {status}")  # noqa: T201


def test_simple_request() -> None:
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "required": ["name"],
    }
    spec = {
        "openapi": "3.0.4",
        "info": {"title": "Input", "version": "1"},
        "paths": {
            "/item": {
                "post": {
                    "operationId": "create",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": schema}},
                    },
                    "responses": {"204": {"description": "Created"}},
                }
            }
        },
    }
    validator = Draft202012Validator(Mapper(spec=spec).map_tools()[0]["inputSchema"])
    assert validator.is_valid({"requestBody": {"name": "ok"}})
    assert not validator.is_valid({})
    assert not validator.is_valid({"requestBody": {}})
    assert not validator.is_valid({"requestBody": {"name": 1}})


def test_tuple_request() -> None:
    schema = {
        "type": "object",
        "properties": {
            "value": {
                "type": "array",
                "prefixItems": [{"type": "string"}],
                "items": False,
            }
        },
        "required": ["value"],
    }
    spec = {
        "openapi": "3.1.2",
        "info": {"title": "Tuple input", "version": "1"},
        "paths": {
            "/item": {
                "post": {
                    "operationId": "create",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": schema}},
                    },
                    "responses": {"204": {"description": "Created"}},
                }
            }
        },
    }
    validator = Draft202012Validator(Mapper(spec=spec).map_tools()[0]["inputSchema"])
    assert validator.is_valid({"requestBody": {"value": ["ok"]}})
    assert not validator.is_valid({"requestBody": {"value": [1]}})
    assert not validator.is_valid({"requestBody": {"value": ["ok", "extra"]}})
