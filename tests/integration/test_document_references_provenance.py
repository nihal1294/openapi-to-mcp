"""Generation provenance and Path Item reference integration."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.cli import cli
from openapi_to_mcp.common.exceptions import MappingError
from openapi_to_mcp.common.operations import iter_operations
from openapi_to_mcp.mapping.mapper import Mapper

if TYPE_CHECKING:
    from pathlib import Path


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _spec() -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "Documents", "version": "1"},
        "paths": {"/items/{id}": {"$ref": "paths.json#/item", "summary": "Items"}},
    }


def _path_item() -> dict:
    return {
        "item": {
            "parameters": [
                {
                    "name": "id",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string"},
                }
            ],
            "get": {
                "operationId": "getItem",
                "responses": {"200": {"description": "OK"}},
            },
        }
    }


def test_reference_provenance_and_inherited_path_parameters(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "private-source.json"
    output = tmp_path / "generated"
    _write(source, _spec())
    _write(tmp_path / "paths.json", _path_item())
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    spec = SpecLoader(str(source)).load_and_validate()
    operation = iter_operations(spec)[0]
    assert operation.path == "/items/{id}"
    assert operation.path_item["summary"] == "Items"
    tool = Mapper(spec).map_tools()[0]
    assert tool["inputSchema"]["required"] == ["id"]
    args = ["generate", "-o", str(source), "-d", str(output), "--provenance"]
    runner = CliRunner()
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, result.output
    report = json.loads((output / "generation_report.json").read_text())
    first = report["provenance"]["spec"]["references_digest"]
    assert first["count"] == 1
    assert first["scope"] == "loaded-reference-identities-and-text-sha256-v1"
    assert "paths.json" not in json.dumps(report["provenance"])
    assert "private-source.json" not in json.dumps(report["provenance"])
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, result.output
    assert (
        json.loads((output / "generation_report.json").read_text())["provenance"][
            "spec"
        ]["references_digest"]
        == first
    )
    changed = _path_item()
    changed["item"]["get"]["responses"]["200"]["description"] = "Changed"
    _write(tmp_path / "paths.json", changed)
    result = runner.invoke(cli, args)
    assert result.exit_code == 0, result.output
    after = json.loads((output / "generation_report.json").read_text())["provenance"][
        "spec"
    ]["references_digest"]
    assert after["value"] != first["value"]


def test_conflicting_and_cyclic_path_item_refs_fail() -> None:
    spec = {
        "paths": {"/items": {"$ref": "#/components/pathItems/Item", "get": {}}},
        "components": {"pathItems": {"Item": {"get": {}}}},
    }
    with pytest.raises(MappingError, match="Conflicting Path Item"):
        iter_operations(spec)
    spec["components"]["pathItems"]["Item"] = {"$ref": "#/components/pathItems/Item"}
    with pytest.raises(MappingError, match="cyclic Path Item"):
        iter_operations(spec)


def test_provenance_shape_without_references_is_unchanged() -> None:
    from openapi_to_mcp.commands.generation_provenance import build_provenance  # noqa: PLC0415
    from tests.integration.test_generation_provenance import _settings  # noqa: PLC0415

    kwargs = {
        "source_kind": "file",
        "spec_digest": "a" * 64,
        "settings": _settings(),
        "policy": None,
    }
    assert build_provenance(**kwargs) == build_provenance(
        **kwargs, reference_digests={}
    )


@pytest.mark.parametrize("index", ["-1", "00", "+0"])
def test_path_item_rejects_invalid_pointer_array_indexes(index: str) -> None:
    spec = {"paths": {"/items": {"$ref": f"#/items/{index}"}}, "items": [{"get": {}}]}
    with pytest.raises(MappingError, match="Unresolved Path Item reference"):
        iter_operations(spec)
