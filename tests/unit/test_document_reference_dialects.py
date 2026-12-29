"""Effective dialects from referenced OpenAPI documents are preserved."""

import json

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.mapping.mapper import Mapper

_DRAFT7 = "http://json-schema.org/draft-07/schema#"
_DRAFT2020 = "https://json-schema.org/draft/2020-12/schema"


def _write(path, value) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _source(ref: str, *, version: str = "3.1.0", path_item: bool = False) -> dict:
    item = (
        {"$ref": ref}
        if path_item
        else {
            "post": {
                "operationId": "send",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"$ref": ref}}},
                },
                "responses": {"200": {"description": "OK"}},
            }
        }
    )
    return {
        "openapi": version,
        "info": {"title": "Source", "version": "1"},
        "paths": {"/item": item},
    }


def _external(
    schema: object, *, version: str = "3.1.0", dialect: str | None = _DRAFT7
) -> dict:
    result = {
        "openapi": version,
        "info": {"title": "External", "version": "1"},
        "paths": {},
        "components": {"schemas": {"Item": schema}},
    }
    if dialect is not None:
        result["jsonSchemaDialect"] = dialect
    return result


def test_unsupported_external_default_rejected_before_rebasing(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("other.json#/components/schemas/Item"))
    _write(
        tmp_path / "other.json",
        _external({"type": "array", "items": [{"type": "string"}]}),
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="Unsupported inherited schema dialect"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize("ancestor_override", [False, True])
def test_supported_override_supersedes_unsupported_document_default(
    tmp_path, monkeypatch, ancestor_override
) -> None:
    source = tmp_path / "openapi.json"
    suffix = "/properties/value" if ancestor_override else ""
    _write(source, _source("other.json#/components/schemas/Item" + suffix))
    schema = (
        {
            "$schema": _DRAFT2020,
            "type": "object",
            "properties": {"value": {"type": "string"}},
        }
        if ancestor_override
        else {"$schema": _DRAFT2020, "type": "string"}
    )
    _write(tmp_path / "other.json", _external(schema))
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    assert (
        Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]["type"]
        == "string"
    )


def test_unsupported_schema_ancestor_can_be_overridden_by_selected_schema(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("other.json#/components/schemas/Item/properties/value"))
    _write(
        tmp_path / "other.json",
        _external(
            {
                "$schema": _DRAFT7,
                "type": "object",
                "properties": {"value": {"$schema": _DRAFT2020, "type": "string"}},
            }
        ),
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    assert (
        Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]["type"]
        == "string"
    )


@pytest.mark.parametrize(
    ("source_version", "external_version"), [("3.0.3", "3.1.0"), ("3.1.0", "3.0.3")]
)
def test_cross_version_openapi_schema_defaults_are_rejected(
    tmp_path, monkeypatch, source_version, external_version
) -> None:
    source = tmp_path / "openapi.json"
    _write(
        source, _source("other.json#/components/schemas/Item", version=source_version)
    )
    _write(
        tmp_path / "other.json",
        _external(
            {"type": "string", "nullable": True}, version=external_version, dialect=None
        ),
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match=r"Incompatible OpenAPI 3\.0"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize("override", [False, True])
def test_referenced_operation_nested_schema_uses_external_default(
    tmp_path, monkeypatch, override
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("other.json#/paths/~1external", path_item=True))
    ext = _external({"type": "string"})
    schema = {"type": "string"}
    if override:
        schema["$schema"] = _DRAFT2020
    ext["paths"]["/external"] = {
        "get": {
            "operationId": "fetch",
            "parameters": [{"name": "q", "in": "query", "schema": schema}],
            "responses": {"200": {"description": "OK"}},
        }
    }
    _write(tmp_path / "other.json", ext)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    if not override:
        with pytest.raises(
            SpecLoaderError, match="Unsupported inherited schema dialect"
        ):
            SpecLoader(str(source)).load_and_validate()
    else:
        spec = SpecLoader(str(source)).load_and_validate()
        assert (
            Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["q"]["type"]
            == "string"
        )


def test_unrelated_default_without_selected_schema_does_not_block_path_item(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("other.json#/paths/~1external", path_item=True))
    ext = _external({"type": "array", "items": [{"type": "string"}]})
    ext["paths"]["/external"] = {
        "get": {"operationId": "fetch", "responses": {"200": {"description": "OK"}}}
    }
    _write(tmp_path / "other.json", ext)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    assert (
        Mapper(SpecLoader(str(source)).load_and_validate()).map_tools()[0]["name"]
        == "fetch"
    )


def test_reference_chain_checks_each_external_document(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("first.json#/components/schemas/Item"))
    _write(
        tmp_path / "first.json",
        _external({"$ref": "second.json#/components/schemas/Item"}, dialect=_DRAFT2020),
    )
    _write(tmp_path / "second.json", _external({"type": "string"}))
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="Unsupported inherited schema dialect"):
        SpecLoader(str(source)).load_and_validate()
