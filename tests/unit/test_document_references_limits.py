"""Limit and mapping contracts for local document references."""

import json
from typing import TYPE_CHECKING

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.common.exceptions import SpecLoaderError

if TYPE_CHECKING:
    from pathlib import Path


def _spec(ref: str) -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "References", "version": "1"},
        "paths": {},
        "components": {"schemas": {"Item": {"$ref": ref}}},
    }


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def test_mapped_request_body_uses_bundled_schema(tmp_path, monkeypatch) -> None:
    from openapi_to_mcp.mapping.mapper import Mapper  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    spec = _spec("other.json#/Item")
    spec["paths"] = {
        "/item": {
            "post": {
                "operationId": "createItem",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {"schema": {"$ref": "other.json#/Item"}}
                    },
                },
                "responses": {"200": {"description": "OK"}},
            }
        }
    }
    _write(source, spec)
    _write(
        tmp_path / "other.json",
        {"Item": {"type": "object", "properties": {"name": {"type": "string"}}}},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    result = Mapper(SpecLoader(str(source)).load_and_validate()).map_tools()
    body = result[0]["inputSchema"]["properties"]["requestBody"]
    assert body["properties"]["name"]["type"] == "string"


def test_document_count_and_depth_limits(tmp_path, monkeypatch) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, _spec("first.json#/Item"))
    _write(tmp_path / "first.json", {"Item": {"$ref": "second.json#/Item"}})
    _write(tmp_path / "second.json", {"Item": {"type": "string"}})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    monkeypatch.setattr(bundle, "MAX_DOCUMENTS", 2)
    with pytest.raises(SpecLoaderError, match="count limit"):
        SpecLoader(str(source)).load_and_validate()
    monkeypatch.setattr(bundle, "MAX_DOCUMENTS", 32)
    monkeypatch.setattr(bundle, "MAX_REFERENCE_DEPTH", 1)
    with pytest.raises(SpecLoaderError, match="depth limit"):
        SpecLoader(str(source)).load_and_validate()


def test_failed_reload_invalidates_provenance(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    spec = _spec("#/components/schemas/Other")
    spec["components"]["schemas"]["Other"] = {"type": "string"}
    _write(source, spec)
    loader = SpecLoader(str(source))
    monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    loader.load_and_validate()
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", "")
    with pytest.raises(SpecLoaderError, match="nonempty"):
        loader.load_and_validate()
    with pytest.raises(SpecLoaderError, match="no validated"):
        loader.loaded_text_sha256()


def test_total_limit_and_network_access_are_enforced(tmp_path, monkeypatch) -> None:
    import openapi_to_mcp.adapters.document_reference_bundle as bundle  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, _spec("other.json#/Item"))
    _write(tmp_path / "other.json", {"Item": {"type": "string"}})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    monkeypatch.setattr(bundle, "MAX_TOTAL_BYTES", source.stat().st_size + 2)
    with pytest.raises(SpecLoaderError, match="total size limit"):
        SpecLoader(str(source)).load_and_validate()

    def reject_network(*_args, **_kwargs):
        raise AssertionError("network access was attempted")

    monkeypatch.setattr("requests.get", reject_network)
    _write(source, _spec("https://example.invalid/doc.json#/Item"))
    with pytest.raises(SpecLoaderError, match="Unsupported reference identity"):
        SpecLoader(str(source)).load_and_validate()
    with pytest.raises(SpecLoaderError, match="local source"):
        SpecLoader("https://example.invalid/openapi.json").load_and_validate()
