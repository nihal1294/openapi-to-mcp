"""Additional external reference scope edge cases."""

import json

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.mapping.mapper import Mapper


def _write(path, value) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _source(ref: str) -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "Scope", "version": "1"},
        "paths": {
            "/item": {
                "post": {
                    "operationId": "createItem",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": ref}}},
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }


def test_legacy_openapi_cannot_silently_inherit_2020_schema_dialect(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    spec = _source("schema.json#/$defs/Item")
    spec["openapi"] = "3.0.3"
    _write(source, spec)
    _write(
        tmp_path / "schema.json",
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$defs": {"Item": {"type": "string"}},
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match=r"ancestor \$schema"):
        SpecLoader(str(source)).load_and_validate()


def test_overdeep_fragment_rejected_before_pointer_traversal(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#" + "/a" * 257))
    _write(tmp_path / "schema.json", {})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="pointer exceeds the depth limit"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize("name", ["$id", "$schema", "$dynamicAnchor"])
def test_schema_property_name_is_not_itself_a_scope_keyword(
    tmp_path, monkeypatch, name
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#/properties/" + name))
    _write(
        tmp_path / "schema.json",
        {"type": "object", "properties": {name: {"type": "string"}}},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    assert (
        Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]["type"]
        == "string"
    )


def test_scope_boundary_inside_array_and_escaped_property_is_rejected(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#/allOf/0/properties/a~1b/$defs/Item"))
    _write(
        tmp_path / "schema.json",
        {
            "allOf": [
                {
                    "properties": {
                        "a/b": {
                            "$id": "scoped/base.json",
                            "$defs": {"Item": {"$ref": "child.json"}},
                        }
                    }
                }
            ]
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match=r"ancestor \$id"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize("openapi_annotation", ["not-openapi", "3.1.0"])
def test_standalone_schema_openapi_annotation_does_not_hide_anchor(
    tmp_path, monkeypatch, openapi_annotation
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#Entry"))
    _write(
        tmp_path / "schema.json",
        {"openapi": openapi_annotation, "$anchor": "Entry", "type": "string"},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    assert (
        Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]["type"]
        == "string"
    )


def test_external_openapi_schema_ancestor_id_is_rejected(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("other.json#/components/schemas/Container/$defs/Item"))
    _write(
        tmp_path / "other.json",
        {
            "openapi": "3.1.0",
            "info": {"title": "External", "version": "1"},
            "paths": {},
            "components": {
                "schemas": {
                    "Container": {
                        "$id": "scoped/base.json",
                        "$defs": {"Item": {"$ref": "child.json"}},
                    }
                }
            },
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match=r"ancestor \$id"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize("keyword", ["$dynamicAnchor", "$recursiveAnchor"])
def test_inherited_dynamic_resource_anchor_is_rejected(
    tmp_path, monkeypatch, keyword
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#/$defs/Item"))
    _write(
        tmp_path / "schema.json",
        {keyword: "boundary", "$defs": {"Item": {"$ref": "child.json"}}},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="ancestor"):
        SpecLoader(str(source)).load_and_validate()
