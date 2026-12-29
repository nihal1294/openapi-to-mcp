"""Single-document schema anchors work without local file opt-in."""

import json

import pytest

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.mapping.mapper import Mapper


def _spec(ref: str) -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "Anchors", "version": "1"},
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


def test_default_loader_resolves_anchor_without_rewriting_examples(
    tmp_path, monkeypatch
) -> None:
    source = tmp_path / "openapi.json"
    spec = _spec("#Entry")
    media = spec["paths"]["/item"]["post"]["requestBody"]["content"]["application/json"]
    media["examples"] = {"example": {"value": {"$ref": "#not-a-schema-anchor"}}}
    source.write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    loaded = SpecLoader(str(source)).load_and_validate()
    assert (
        loaded["paths"]["/item"]["post"]["requestBody"]["content"]["application/json"][
            "examples"
        ]
        == media["examples"]
    )
    tool = Mapper(loaded).map_tools()[0]
    assert tool["inputSchema"]["properties"]["requestBody"]["type"] == "string"


@pytest.mark.parametrize("case", ["missing", "duplicate", "identity"])
def test_default_loader_rejects_unresolvable_anchor_scope(
    tmp_path, monkeypatch, case
) -> None:
    spec = _spec("#Entry" if case != "missing" else "#Missing")
    if case == "duplicate":
        spec["components"]["schemas"]["Other"] = {"$anchor": "Entry", "type": "string"}
    if case == "identity":
        spec["components"]["schemas"]["Item"]["$id"] = "nested.json"
    source = tmp_path / "openapi.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    with pytest.raises(SpecLoaderError, match=r"anchor|identity"):
        SpecLoader(str(source)).load_and_validate()


def test_component_schema_anchor_and_existing_pointer_are_normalized_safely(
    tmp_path, monkeypatch
) -> None:
    spec = _spec("#/components/schemas/Alias")
    spec["components"]["schemas"]["Alias"] = {"$ref": "#Entry"}
    spec["components"]["schemas"]["Item"]["examples"] = [
        {"$ref": "#not-a-schema-anchor"}
    ]
    source = tmp_path / "openapi.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    loaded = SpecLoader(str(source)).load_and_validate()
    assert (
        loaded["components"]["schemas"]["Alias"]["$ref"] == "#/components/schemas/Item"
    )
    assert loaded["components"]["schemas"]["Item"]["examples"] == [
        {"$ref": "#not-a-schema-anchor"}
    ]
    assert (
        Mapper(loaded).map_tools()[0]["inputSchema"]["properties"]["requestBody"][
            "type"
        ]
        == "string"
    )


def test_default_cli_generation_resolves_component_anchor(
    tmp_path, monkeypatch
) -> None:
    from click.testing import CliRunner  # noqa: PLC0415

    from openapi_to_mcp.cli import cli  # noqa: PLC0415

    spec = _spec("#/components/schemas/Alias")
    spec["components"]["schemas"]["Alias"] = {"$ref": "#Entry"}
    source = tmp_path / "openapi.json"
    source.write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    monkeypatch.setattr(
        "requests.get",
        lambda *_args, **_kwargs: pytest.fail("unexpected network fetch"),
    )
    output = tmp_path / "out"
    result = CliRunner().invoke(cli, ["generate", "-o", str(source), "-d", str(output)])
    assert result.exit_code == 0, result.output
    assert (output / "src" / "runtime" / "generated.ts").is_file()


@pytest.mark.parametrize("bundled", [False, True])
@pytest.mark.parametrize("name", ["Entry", "literal"])
def test_link_payloads_are_data_during_anchor_resolution(
    tmp_path, monkeypatch, name, *, bundled: bool
) -> None:
    source = tmp_path / "openapi.json"
    spec = _spec("#Entry")
    link = {
        "operationId": "createItem",
        "requestBody": {"schema": {"$ref": f"#{name}"}, "tag": {"$anchor": "Entry"}},
        "parameters": {"id": f"#{name}"},
    }
    spec["paths"]["/item"]["post"]["responses"]["200"]["links"] = {"related": link}
    source.write_text(json.dumps(spec), encoding="utf-8")
    if bundled:
        monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    else:
        monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    loaded = SpecLoader(str(source)).load_and_validate()
    operation = loaded["paths"]["/item"]["post"]
    assert operation["responses"]["200"]["links"]["related"] == link
    assert operation["requestBody"]["content"]["application/json"]["schema"][
        "$ref"
    ] == ("#/components/schemas/Item")
