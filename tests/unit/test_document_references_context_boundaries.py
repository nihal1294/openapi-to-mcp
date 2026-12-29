"""Adjacent traversal-context regressions."""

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


def test_parameter_array_references_are_followed(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(
        source,
        {
            "openapi": "3.1.0",
            "info": {"title": "Parameters", "version": "1"},
            "paths": {
                "/item": {
                    "get": {
                        "operationId": "fetch",
                        "parameters": [{"$ref": "params.json#/parameter"}],
                        "responses": {"200": {"description": "OK"}},
                    }
                }
            },
        },
    )
    _write(
        tmp_path / "params.json",
        {"parameter": {"name": "q", "in": "query", "schema": {"$ref": "type.json"}}},
    )
    _write(tmp_path / "type.json", {"type": "string"})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    tool = Mapper(spec).map_tools()[0]
    assert tool["inputSchema"]["properties"]["q"]["type"] == "string"


def test_unrecognized_openapi_fields_are_not_followed(tmp_path) -> None:
    from openapi_to_mcp.adapters.document_reference_bundle import DocumentBundler  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, {})
    data = {"$ref": "must-not-read.json"}
    spec = {
        "info": {"unrelated": data},
        "paths": {"/item": {"get": {"unrecognized": data}}, "x-paths-data": data},
    }
    loaded = DocumentBundler(str(source), str(tmp_path)).bundle(spec)
    assert loaded["info"]["unrelated"] == data
    assert loaded["paths"]["/item"]["get"]["unrecognized"] == data
    assert loaded["paths"]["x-paths-data"] == data


def test_callback_path_references_are_followed(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(
        source,
        {
            "openapi": "3.1.0",
            "info": {"title": "Callbacks", "version": "1"},
            "paths": {
                "/submit": {
                    "post": {
                        "operationId": "submit",
                        "responses": {"200": {"description": "OK"}},
                        "callbacks": {
                            "done": {"{$request.body#/url}": {"$ref": "callback.json"}}
                        },
                    }
                }
            },
        },
    )
    _write(
        tmp_path / "callback.json",
        {"post": {"responses": {"200": {"description": "OK"}}}},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loaded = SpecLoader(str(source)).load_and_validate()
    path = loaded["paths"]["/submit"]["post"]["callbacks"]["done"][
        "{$request.body#/url}"
    ]
    assert path["$ref"].startswith("#/x-openapi-mcp-reference-documents/")


def test_same_target_in_distinct_contexts_is_not_rebased_twice(tmp_path) -> None:
    from openapi_to_mcp.adapters.document_reference_bundle import DocumentBundler  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, {})
    _write(tmp_path / "shared.json", {"entry": {"$ref": "target.json"}})
    _write(tmp_path / "target.json", {"type": "object"})
    spec = {
        "paths": {
            "/schema": _operation("one", "shared.json#/entry"),
            "/path": {"$ref": "shared.json#/entry"},
        }
    }
    loaded = DocumentBundler(str(source), str(tmp_path)).bundle(spec)
    documents = loaded["x-openapi-mcp-reference-documents"]
    entry = next(value["entry"] for value in documents.values() if "entry" in value)
    assert entry["$ref"].startswith("#/x-openapi-mcp-reference-documents/")
    assert len(documents) == 2


def test_depth_limit_prevents_reading_target(tmp_path, monkeypatch) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415
    from openapi_to_mcp.common.exceptions import SpecLoaderError  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(
        source,
        {
            "openapi": "3.1.0",
            "info": {"title": "Depth", "version": "1"},
            "paths": {"/a": _operation("one", "target.json")},
        },
    )
    _write(tmp_path / "target.json", {"type": "string"})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    monkeypatch.setattr(bundle, "MAX_REFERENCE_DEPTH", 0)
    monkeypatch.setattr(
        bundle, "read_document", lambda *_args: pytest.fail("unexpected reference read")
    )
    with pytest.raises(SpecLoaderError, match="depth limit"):
        SpecLoader(str(source)).load_and_validate()
