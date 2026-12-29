"""Reference normalization and named component map regressions."""

import json

import pytest

from openapi_to_mcp.adapters.document_reference_bundle import DocumentBundler
from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.mapping.mapper import Mapper


def _write(path, value) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.mark.parametrize("ref", ["#Entry", "openapi.json#/components/schemas/Item"])
def test_source_identity_refs_are_rewritten_to_local_pointers(
    tmp_path, monkeypatch, ref
) -> None:
    spec = {
        "openapi": "3.2.0",
        "info": {"title": "Source", "version": "1"},
        "components": {"schemas": {"Item": {"$anchor": "Entry", "type": "string"}}},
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
    source = tmp_path / "openapi.json"
    _write(source, spec)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loaded = SpecLoader(str(source)).load_and_validate()
    body = loaded["paths"]["/item"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    assert body["$ref"] == "#/components/schemas/Item"
    tool = Mapper(loaded).map_tools()[0]
    assert tool["inputSchema"]["properties"]["requestBody"]["type"] == "string"


@pytest.mark.parametrize(
    "map_name",
    [
        "schemas",
        "responses",
        "parameters",
        "requestBodies",
        "headers",
        "securitySchemes",
        "links",
        "callbacks",
        "pathItems",
        "mediaTypes",
    ],
)
@pytest.mark.parametrize("entry_name", ["example", "x-item"])
def test_component_names_are_not_treated_as_annotation_keywords(
    tmp_path, map_name, entry_name
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, {})
    _write(tmp_path / "other.json", {"type": "string"})
    spec = {"components": {map_name: {entry_name: {"$ref": "other.json"}}}}
    loaded = DocumentBundler(str(source), str(tmp_path)).bundle(spec)
    ref = loaded["components"][map_name][entry_name]["$ref"]
    assert ref.startswith("#/x-openapi-mcp-reference-documents/")


def test_component_examples_preserve_literal_reference_data(tmp_path) -> None:
    source = tmp_path / "openapi.json"
    _write(source, {})
    spec = {
        "components": {
            "examples": {
                "example": {"value": {"$ref": "https://example.invalid/literal"}}
            }
        }
    }
    loaded = DocumentBundler(str(source), str(tmp_path)).bundle(spec)
    assert (
        loaded["components"]["examples"]["example"]["value"]["$ref"]
        == "https://example.invalid/literal"
    )


def test_named_path_items_resolve_in_generated_tools(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    spec = {
        "openapi": "3.2.0",
        "info": {"title": "Path Items", "version": "1"},
        "paths": {
            "/first": {"$ref": "#/components/pathItems/x-item"},
            "/second": {"$ref": "#/components/pathItems/example"},
        },
        "components": {
            "pathItems": {
                "x-item": {"$ref": "first.json"},
                "example": {"$ref": "second.json"},
            }
        },
    }
    _write(source, spec)
    for name in ("first", "second"):
        _write(
            tmp_path / f"{name}.json",
            {"get": {"operationId": name, "responses": {"200": {"description": "OK"}}}},
        )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loaded = SpecLoader(str(source)).load_and_validate()
    assert {tool["name"] for tool in Mapper(loaded).map_tools()} == {"first", "second"}
