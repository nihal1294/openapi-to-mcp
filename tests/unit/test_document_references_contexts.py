"""Follow referenced fragments without interpreting adjacent literal data."""

import json

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.mapping.mapper import Mapper


def _write(path, value) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _operation(name: str, ref: str) -> dict:
    return {
        "post": {
            "operationId": name,
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": {"$ref": ref}}},
            },
            "responses": {"200": {"description": "OK"}},
        }
    }


def test_referenced_literal_named_fragments_are_followed_without_unrelated_reads(
    tmp_path, monkeypatch
) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Fragment", "version": "1"},
        "paths": {
            "/example": _operation("one", "schemas.json#/example"),
            "/extension": _operation("two", "schemas.json#/x-item"),
        },
    }
    _write(source, spec)
    _write(
        tmp_path / "schemas.json",
        {
            "example": {"$ref": "type.json"},
            "x-item": {"$ref": "type.json"},
            "unused": {"$ref": "unused.json"},
            "x-unrelated": {"$ref": "hidden.json"},
            "$defs": {"unused": {"$ref": "definition.json"}},
        },
    )
    _write(
        tmp_path / "type.json",
        {
            "type": "string",
            "x-data": {"$ref": "extension.json"},
            "unrelated": {"$ref": "unrelated.json"},
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    reads = []
    read = bundle.read_document

    def capture(root, path):
        reads.append(path.name)
        return read(root, path)

    monkeypatch.setattr(bundle, "read_document", capture)
    loaded = SpecLoader(str(source)).load_and_validate()
    assert reads == ["schemas.json", "type.json"]
    assert {tool["name"] for tool in Mapper(loaded).map_tools()} == {"one", "two"}
    assert (
        len(
            SpecLoader(str(source)).load_and_validate()[
                "x-openapi-mcp-reference-documents"
            ]
        )
        == 2
    )


def test_link_object_payload_refs_are_literal_in_source_and_external_targets(
    tmp_path, monkeypatch
) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    literal = {"$ref": "do-not-read.json"}
    link = {
        "operationId": "one",
        "parameters": {"id": "$response.body#/id"},
        "requestBody": literal,
    }
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Links", "version": "1"},
        "paths": {
            "/a": {
                "get": {
                    "operationId": "one",
                    "responses": {
                        "200": {
                            "description": "OK",
                            "links": {
                                "inline": link,
                                "remote": {"$ref": "links.json#/entry"},
                            },
                        }
                    },
                }
            }
        },
        "components": {
            "links": {"x-link": link},
            "examples": {"example": {"value": literal}},
        },
        "x-extra": literal,
    }
    _write(source, spec)
    _write(
        tmp_path / "links.json", {"entry": link, "unused": {"$ref": "not-used.json"}}
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    reads = []
    read = bundle.read_document

    def capture(root, path):
        reads.append(path.name)
        return read(root, path)

    monkeypatch.setattr(bundle, "read_document", capture)
    loaded = SpecLoader(str(source)).load_and_validate()
    assert reads == ["links.json"]
    assert loaded["components"]["links"]["x-link"]["requestBody"] == literal
    assert (
        loaded["components"]["links"]["x-link"]["parameters"]["id"]
        == "$response.body#/id"
    )
    assert (
        next(iter(loaded["x-openapi-mcp-reference-documents"].values()))["entry"]
        == link
    )
    assert loaded["components"]["examples"]["example"]["value"] == literal


def test_context_traversal_node_limit(tmp_path, monkeypatch) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415
    from openapi_to_mcp.common.exceptions import SpecLoaderError  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(
        source,
        {"openapi": "3.1.0", "info": {"title": "Limit", "version": "1"}, "paths": {}},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    monkeypatch.setattr(bundle, "_MAX_NODES", 1)
    with pytest.raises(SpecLoaderError, match="traversal exceeds the node limit"):
        SpecLoader(str(source)).load_and_validate()


def test_link_parameter_data_is_never_resolved_even_when_not_validated(
    tmp_path,
) -> None:
    from openapi_to_mcp.adapters.document_reference_bundle import DocumentBundler  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, {})
    literal = {"$ref": "must-not-read.json"}
    spec = {
        "components": {
            "links": {"x-link": {"parameters": {"id": literal}, "requestBody": literal}}
        }
    }
    loaded = DocumentBundler(str(source), str(tmp_path)).bundle(spec)
    link = loaded["components"]["links"]["x-link"]
    assert link["parameters"]["id"] == literal
    assert link["requestBody"] == literal
