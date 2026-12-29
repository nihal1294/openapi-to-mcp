"""Additional selected-document dialect compatibility checks."""

import json

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.mapping.mapper import Mapper


def _write(path, value) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _source(version: str, ref: str, *, path_item: bool = False) -> dict:
    path = (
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
        "paths": {"/item": path},
    }


def _external(version: str) -> dict:
    return {
        "openapi": version,
        "info": {"title": "External", "version": "1"},
        "paths": {},
        "components": {"schemas": {"Item": {"type": "string", "nullable": True}}},
    }


def test_legacy_source_and_external_schema_preserve_nullable(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("3.0.3", "other.json#/components/schemas/Item"))
    _write(tmp_path / "other.json", _external("3.0.3"))
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    schema = Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]
    assert set(schema["type"]) == {"string", "null"}


@pytest.mark.parametrize(
    ("source_version", "external_version"), [("3.0.3", "3.1.0"), ("3.1.0", "3.0.3")]
)
def test_cross_version_fragment_without_schemas_is_allowed(
    tmp_path, monkeypatch, source_version, external_version
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source(source_version, "other.json#/paths/~1a", path_item=True))
    ext = _external(external_version)
    ext["paths"]["/a"] = {
        "get": {"operationId": "fetch", "responses": {"200": {"description": "OK"}}}
    }
    _write(tmp_path / "other.json", ext)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    assert (
        Mapper(SpecLoader(str(source)).load_and_validate()).map_tools()[0]["name"]
        == "fetch"
    )


def test_boolean_schema_nodes_count_towards_dialect_work_budget(
    tmp_path, monkeypatch
) -> None:
    import openapi_to_mcp.adapters.document_reference_dialects as dialects  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, _source("3.1.0", "other.json#/components/schemas/Item"))
    ext = _external("3.1.0")
    ext["components"]["schemas"]["Item"] = {"allOf": [True] * 20}
    _write(tmp_path / "other.json", ext)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    monkeypatch.setattr(dialects, "_MAX_NODES", 5)
    with pytest.raises(
        SpecLoaderError, match="dialect traversal exceeds the node limit"
    ):
        SpecLoader(str(source)).load_and_validate()


def test_cross_version_schema_override_does_not_make_legacy_runtime_compatible(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("3.0.3", "other.json#/components/schemas/Item"))
    ext = _external("3.1.0")
    ext["components"]["schemas"]["Item"] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "string",
    }
    _write(tmp_path / "other.json", ext)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="Incompatible OpenAPI"):
        SpecLoader(str(source)).load_and_validate()


def test_explicit_supported_external_default_is_accepted(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("3.1.0", "other.json#/components/schemas/Item"))
    ext = _external("3.1.0")
    ext["jsonSchemaDialect"] = "https://json-schema.org/draft/2020-12/schema"
    ext["components"]["schemas"]["Item"] = {"type": "string"}
    _write(tmp_path / "other.json", ext)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    assert (
        Mapper(spec).map_tools()[0]["inputSchema"]["properties"]["requestBody"]["type"]
        == "string"
    )


def test_schema_like_data_in_selected_operation_does_not_trigger_default(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _source("3.1.0", "other.json#/paths/~1a", path_item=True))
    ext = _external("3.1.0")
    ext["jsonSchemaDialect"] = "http://json-schema.org/draft-07/schema#"
    ext["paths"]["/a"] = {
        "get": {
            "operationId": "fetch",
            "responses": {
                "200": {
                    "description": "OK",
                    "links": {
                        "l": {
                            "operationId": "fetch",
                            "requestBody": {
                                "schema": {"$schema": "bad", "$ref": "not-a-file.json"}
                            },
                        }
                    },
                }
            },
        }
    }
    _write(tmp_path / "other.json", ext)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    assert (
        Mapper(SpecLoader(str(source)).load_and_validate()).map_tools()[0]["name"]
        == "fetch"
    )


def test_unsupported_external_default_stops_before_child_file_read(
    tmp_path, monkeypatch
) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, _source("3.1.0", "other.json#/components/schemas/Item"))
    ext = _external("3.1.0")
    ext["jsonSchemaDialect"] = "http://json-schema.org/draft-07/schema#"
    ext["components"]["schemas"]["Item"] = {"$ref": "child.json"}
    _write(tmp_path / "other.json", ext)
    _write(tmp_path / "child.json", {"type": "string"})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    reads = []
    read = bundle.read_document

    def capture(root, path):
        reads.append(path.name)
        return read(root, path)

    monkeypatch.setattr(bundle, "read_document", capture)
    with pytest.raises(SpecLoaderError, match="Unsupported inherited schema dialect"):
        SpecLoader(str(source)).load_and_validate()
    assert reads == ["other.json"]
