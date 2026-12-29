"""Contracts for local-only, opt-in multi-document references."""

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

import pytest

from openapi_to_mcp.adapters.document_reference_bundle import DocumentBundler
from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.common.exceptions import SpecLoaderError


def _spec(ref: str) -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "References", "version": "1"},
        "paths": {},
        "components": {"schemas": {"Item": {"$ref": ref}}},
    }


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def test_multihop_local_fragments_are_rebased_and_validated(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec("schemas/first.yaml#/$defs/Entry"))
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas/first.yaml").write_text(
        '$defs:\n  Entry:\n    type: object\n    properties:\n      nested:\n        $ref: "second.json#/nested"\n      local:\n        $ref: "#/$defs/Other"\n  Other:\n    type: string\n',
        encoding="utf-8",
    )
    _write(tmp_path / "schemas/second.json", {"nested": {"type": "integer"}})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loader = SpecLoader(str(source))
    spec = loader.load_and_validate()
    documents = spec["x-openapi-mcp-reference-documents"]
    root_ref = spec["components"]["schemas"]["Item"]["$ref"]
    first = documents[root_ref.split("/")[2]]
    entry = first["$defs"]["Entry"]
    assert entry["properties"]["local"]["$ref"].startswith(root_ref.rsplit("/", 2)[0])
    second_ref = entry["properties"]["nested"]["$ref"]
    assert documents[second_ref.split("/")[2]]["nested"] == {"type": "integer"}
    assert len(loader.reference_content_sha256()) == 2
    assert all(
        len(key) == len(value) == 64
        for key, value in loader.reference_content_sha256().items()
    )


def test_default_reference_loading_is_offline(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    source = tmp_path / "openapi.json"
    _write(source, _spec("other.json#/Item"))
    _write(tmp_path / "other.json", {"Item": {"type": "string"}})
    with pytest.raises(SpecLoaderError, match="resolve a local reference"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize(
    "ref",
    [
        "../outside.json#/Item",
        "https://example.com/a.json#/Item",
        "file:///tmp/a.json",
        "a.json#anchor",
        "a.json#/bad~2pointer",
        "a.json?query=1",
    ],
)
def test_rejects_unsupported_identities(tmp_path, monkeypatch, ref) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec(ref))
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError):
        SpecLoader(str(source)).load_and_validate()


def test_symlink_escape_is_rejected(tmp_path, monkeypatch) -> None:
    root = tmp_path / "root"
    root.mkdir()
    source = root / "openapi.json"
    _write(source, _spec("link.json#/Item"))
    _write(tmp_path / "outside.json", {"Item": {"type": "string"}})
    (root / "link.json").symlink_to(tmp_path / "outside.json")
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(root))
    with pytest.raises(SpecLoaderError, match="safely read"):
        SpecLoader(str(source)).load_and_validate()


def test_document_cycles_fail_and_examples_are_unchanged(tmp_path) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec("first.json#/Item"))
    _write(
        tmp_path / "first.json",
        {"Item": {"$ref": "openapi.json#/components/schemas/Item"}},
    )
    with pytest.raises(SpecLoaderError, match="Cyclic references"):
        DocumentBundler(str(source), str(tmp_path)).bundle(_spec("first.json#/Item"))
    spec = _spec("#/components/schemas/Item")
    spec["x-example"] = {"$ref": "https://example.com"}
    spec["components"]["schemas"]["Item"]["example"] = {"$ref": "literal"}
    result = DocumentBundler(str(source), str(tmp_path)).bundle(spec)
    assert result["x-example"] == {"$ref": "https://example.com"}
    assert result["components"]["schemas"]["Item"]["example"] == {"$ref": "literal"}


def test_identity_and_limits_fail_clearly(tmp_path) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec("other.json"))
    _write(tmp_path / "other.json", {"$id": "https://example.com/base"})
    with pytest.raises(SpecLoaderError, match="identity"):
        DocumentBundler(str(source), str(tmp_path)).bundle(_spec("other.json"))


def test_schema_map_names_and_yaml_aliases_are_processed_once(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec("first.yaml#/Item"))
    (tmp_path / "first.yaml").write_text(
        'Item:\n  type: object\n  properties:\n    example: &shared\n      $ref: "second.json#/value"\n    x-custom: *shared\n',
        encoding="utf-8",
    )
    _write(tmp_path / "second.json", {"value": {"type": "string"}})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    docs = spec["x-openapi-mcp-reference-documents"]
    first_ref = spec["components"]["schemas"]["Item"]["$ref"]
    props = docs[first_ref.split("/")[2]]["Item"]["properties"]
    assert props["example"]["$ref"] == props["x-custom"]["$ref"]
    second = docs[props["example"]["$ref"].split("/")[2]]
    assert second["value"] == {"type": "string"}


def test_reference_digests_bind_identity_to_content(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    spec = _spec("a.json#/Item")
    spec["components"]["schemas"]["Other"] = {"$ref": "b.json#/Item"}
    _write(source, spec)
    _write(tmp_path / "a.json", {"Item": {"type": "string"}})
    _write(tmp_path / "b.json", {"Item": {"type": "integer"}})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loader = SpecLoader(str(source))
    loader.load_and_validate()
    before = loader.reference_content_sha256()
    _write(tmp_path / "a.json", {"Item": {"type": "integer"}})
    _write(tmp_path / "b.json", {"Item": {"type": "string"}})
    loader.load_and_validate()
    assert before != loader.reference_content_sha256()


def test_reference_size_limit(tmp_path, monkeypatch) -> None:
    import openapi_to_mcp.adapters.document_reference_io as reference_io  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    _write(source, _spec("large.json#/Item"))
    _write(tmp_path / "large.json", {"Item": {"type": "string"}})
    monkeypatch.setattr(reference_io, "MAX_DOCUMENT_BYTES", 8)
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    with pytest.raises(SpecLoaderError, match="size limit"):
        SpecLoader(str(source)).load_and_validate()


def test_missing_and_escaped_pointer(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.json"
    _write(source, _spec("other.json#/a~1b"))
    _write(tmp_path / "other.json", {"a/b": {"type": "string"}})
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    assert SpecLoader(str(source)).load_and_validate()
    _write(source, _spec("other.json#/missing"))
    with pytest.raises(SpecLoaderError, match="pointer does not exist"):
        SpecLoader(str(source)).load_and_validate()
