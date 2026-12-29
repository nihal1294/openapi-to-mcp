"""Reference identities, source containment, and literal example data."""

import json
from typing import TYPE_CHECKING

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.mapping.mapper import Mapper

if TYPE_CHECKING:
    from pathlib import Path


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _spec(ref: str) -> dict:
    return {
        "openapi": "3.2.0",
        "info": {"title": "References", "version": "1"},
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


def test_standalone_schema_anchor_and_literal_examples(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    external = tmp_path / "schema.json"
    _write(source, _spec("schema.json#Entry"))
    _write(
        external,
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$anchor": "Entry",
            "type": "object",
            "properties": {"value": {"$ref": "#inner"}},
            "$defs": {"item": {"$anchor": "inner", "type": "integer"}},
            "examples": [{"$ref": "https://example.invalid/data"}],
            "default": {"$id": "literal data"},
        },
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loader = SpecLoader(str(source))
    spec = loader.load_and_validate()
    docs = spec["x-openapi-mcp-reference-documents"]
    document = next(iter(docs.values()))
    assert document["examples"] == [{"$ref": "https://example.invalid/data"}]
    assert document["default"] == {"$id": "literal data"}
    assert document["properties"]["value"]["$ref"].endswith("/%24defs/item")
    tool = Mapper(spec).map_tools()[0]
    assert (
        tool["inputSchema"]["properties"]["requestBody"]["properties"]["value"]["type"]
        == "integer"
    )


def test_ambiguous_and_missing_anchors_are_explicit(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec("schema.json#dup"))
    _write(
        tmp_path / "schema.json",
        {"$defs": {"a": {"$anchor": "dup"}, "b": {"$anchor": "dup"}}},
    )
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="Ambiguous local schema anchor"):
        SpecLoader(str(source)).load_and_validate()
    _write(source, _spec("schema.json#missing"))
    with pytest.raises(SpecLoaderError, match="Unresolved local schema anchor"):
        SpecLoader(str(source)).load_and_validate()


def test_local_self_identity_and_unsupported_base(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(tmp_path / "schema.json", {"type": "string"})
    spec = _spec("schema.json")
    spec["$self"] = "./openapi.json"
    _write(source, spec)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    assert SpecLoader(str(source)).load_and_validate()["$self"] == "./openapi.json"
    spec["$self"] = "https://example.invalid/openapi.json"
    _write(source, spec)
    with pytest.raises(SpecLoaderError, match="Unsupported reference identity"):
        SpecLoader(str(source)).load_and_validate()
    spec["$self"] = "different.json"
    _write(source, spec)
    with pytest.raises(SpecLoaderError, match="source file itself"):
        SpecLoader(str(source)).load_and_validate()


def test_selected_source_symlinks_are_rejected(tmp_path, monkeypatch) -> None:
    root = tmp_path / "root"
    root.mkdir()
    inside = root / "real.json"
    _write(inside, _spec("#/components/schemas/Item"))
    link = root / "spec.json"
    link.symlink_to(inside)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(root))
    with pytest.raises(SpecLoaderError, match="safely read"):
        SpecLoader(str(link)).load_and_validate()
    outside = tmp_path / "outside.json"
    _write(outside, _spec("other.json"))
    link.unlink()
    link.symlink_to(outside)
    with pytest.raises(SpecLoaderError, match="safely read"):
        SpecLoader(str(link)).load_and_validate()


def test_source_size_is_limited_before_yaml_parse(tmp_path, monkeypatch) -> None:
    import openapi_to_mcp.adapters.document_reference_io as reference_io  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    source.write_text("x" * 100, encoding="utf-8")
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    monkeypatch.setattr(reference_io, "MAX_DOCUMENT_BYTES", 10)
    monkeypatch.setattr(
        "openapi_to_mcp.adapters.spec_loader.load_yaml_document",
        lambda _value: pytest.fail("unexpected YAML parse"),
    )
    with pytest.raises(SpecLoaderError, match="size limit"):
        SpecLoader(str(source)).load_and_validate()


def test_schema_resource_id_is_rejected_with_keyword(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec("schema.json"))
    _write(tmp_path / "schema.json", {"$id": "schema.json", "type": "string"})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match=r"Unsupported \$id"):
        SpecLoader(str(source)).load_and_validate()


def test_openapi_examples_contain_literal_reference_data(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(tmp_path / "schema.json", {"type": "object"})
    spec = _spec("schema.json")
    media = spec["paths"]["/item"]["post"]["requestBody"]["content"]["application/json"]
    media["examples"] = {
        "sample": {"value": {"$ref": "https://example.invalid/literal"}}
    }
    _write(source, spec)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loaded = SpecLoader(str(source)).load_and_validate()
    item = loaded["paths"]["/item"]["post"]["requestBody"]["content"][
        "application/json"
    ]
    assert item["examples"]["sample"]["value"] == {
        "$ref": "https://example.invalid/literal"
    }


def test_symlinked_root_is_allowed_as_explicit_directory(tmp_path, monkeypatch) -> None:
    root = tmp_path / "real"
    root.mkdir()
    _write(root / "openapi.json", _spec("schema.json"))
    _write(root / "schema.json", {"type": "string"})
    alias = tmp_path / "alias"
    alias.symlink_to(root, target_is_directory=True)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(alias))
    assert SpecLoader(str(alias / "openapi.json")).load_and_validate()
    assert SpecLoader(str(root / "openapi.json")).load_and_validate()
