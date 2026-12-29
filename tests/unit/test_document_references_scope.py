"""External fragment scope and standalone schema anchor indexing."""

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


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("use_anchor", [False, True])
def test_ancestor_id_rejected_before_reading_rebased_child(
    tmp_path, monkeypatch, nested, use_anchor
) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    pointer = "/$defs/Parent/$defs/Item" if nested else "/$defs/Item"
    ref = "schema.json#Entry" if use_anchor else "schema.json#" + pointer
    _write(source, _source(ref))
    item = {"$anchor": "Entry", "$ref": "child.json"}
    document = (
        {"$defs": {"Parent": {"$id": "scoped/base.json", "$defs": {"Item": item}}}}
        if nested
        else {"$id": "scoped/base.json", "$defs": {"Item": item}}
    )
    _write(tmp_path / "schema.json", document)
    _write(tmp_path / "child.json", {"type": "string"})
    scoped = tmp_path / "scoped"
    scoped.mkdir()
    _write(scoped / "child.json", {"type": "integer"})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    reads = []
    read = bundle.read_document

    def capture(root, path):
        reads.append(path.name)
        return read(root, path)

    monkeypatch.setattr(bundle, "read_document", capture)
    with pytest.raises(SpecLoaderError, match=r"ancestor \$id"):
        SpecLoader(str(source)).load_and_validate()
    assert reads == ["schema.json"]


@pytest.mark.parametrize(
    "keyword", ["description", "default", "example", "examples", "x-data", "arbitrary"]
)
def test_anchor_in_annotation_is_not_a_schema_anchor(
    tmp_path, monkeypatch, keyword
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#Ghost"))
    _write(
        tmp_path / "schema.json",
        {"type": "object", keyword: {"$anchor": "Ghost", "type": "string"}},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="Unresolved local schema anchor"):
        SpecLoader(str(source)).load_and_validate()


def test_real_nested_anchor_ignores_annotation_lookalikes(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#Real"))
    _write(
        tmp_path / "schema.json",
        {
            "$defs": {"item": {"$anchor": "Real", "type": "string"}},
            "arbitrary": {"$anchor": "Real"},
            "examples": [{"$anchor": "Real"}],
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    assert (
        Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]["type"]
        == "string"
    )


@pytest.mark.parametrize(
    "ref", ["schema.json#/properties/$id", "schema.json#/example/value"]
)
def test_property_names_and_annotation_objects_are_not_scope_boundaries(
    tmp_path, monkeypatch, ref
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source(ref))
    _write(
        tmp_path / "schema.json",
        {
            "type": "object",
            "properties": {"$id": {"type": "string"}},
            "example": {"$id": "literal", "value": {"type": "string"}},
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    assert (
        Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]["type"]
        == "string"
    )


def test_unsupported_inherited_dialect_is_rejected_before_child_read(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("schema.json#/$defs/Item"))
    _write(
        tmp_path / "schema.json",
        {
            "$schema": "https://example.invalid/dialect",
            "$defs": {"Item": {"$ref": "child.json"}},
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match=r"ancestor \$schema"):
        SpecLoader(str(source)).load_and_validate()
