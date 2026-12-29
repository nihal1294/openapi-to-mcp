"""YAML aliases cannot turn literal instance data into rewritten references."""

import json

import pytest
from click.testing import CliRunner

from openapi_to_mcp.adapters.spec_loader import SpecLoader
from openapi_to_mcp.cli import cli
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.mapping.mapper import Mapper

_SOURCE = """\
openapi: 3.1.0
info: {title: Alias, version: '1'}
components:
  schemas:
    Entry: {$anchor: Entry, type: object}
paths:
  /item:
    post:
      operationId: createItem
      requestBody:
        required: true
        content:
          application/json:
            schema: &shared {$ref: '%s'}
            example: *shared
      responses:
        '200': {description: OK}
"""


@pytest.mark.parametrize("opt_in", [False, True])
def test_source_alias_example_is_unchanged_in_generated_tool(
    tmp_path, monkeypatch, opt_in
) -> None:
    source = tmp_path / "openapi.yaml"
    reference = "target.yaml" if opt_in else "#Entry"
    source.write_text(_SOURCE % reference, encoding="utf-8")
    if opt_in:
        monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
        (tmp_path / "target.yaml").write_text("type: object\n", encoding="utf-8")
    else:
        monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    loaded = SpecLoader(str(source)).load_and_validate()
    media = loaded["paths"]["/item"]["post"]["requestBody"]["content"][
        "application/json"
    ]
    assert media["schema"]["$ref"].startswith("#/")
    assert media["example"] == {"$ref": reference}
    tool = Mapper(loaded).map_tools()[0]
    assert tool["inputSchema"]["properties"]["requestBody"]["examples"] == [
        {"$ref": reference}
    ]
    output = tmp_path / "generated"
    result = CliRunner().invoke(cli, ["generate", "-o", str(source), "-d", str(output)])
    assert result.exit_code == 0, result.output
    generated = (output / "src/runtime/generated.ts").read_text()
    tools_json = generated.split("export const tools = ", 1)[1].split(" as Tool[];", 1)[
        0
    ]
    tools = json.loads(tools_json)
    assert tools[0]["inputSchema"]["properties"]["requestBody"]["examples"] == [
        {"$ref": reference}
    ]


def test_external_schema_alias_example_remains_literal(tmp_path, monkeypatch) -> None:
    source = tmp_path / "openapi.yaml"
    source.write_text(
        (_SOURCE % "outer.yaml").replace("            example: *shared\n", ""),
        encoding="utf-8",
    )
    (tmp_path / "outer.yaml").write_text(
        "type: object\nproperties:\n  item: &shared {$ref: 'inner.yaml'}\nexample: *shared\ndefault: *shared\nenum: [*shared]\nx-literal: *shared\n",
        encoding="utf-8",
    )
    (tmp_path / "inner.yaml").write_text("type: string\n", encoding="utf-8")
    monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    loaded = SpecLoader(str(source)).load_and_validate()
    docs = loaded["x-openapi-mcp-reference-documents"]
    outer = next(doc for doc in docs.values() if "properties" in doc)
    assert outer["properties"]["item"]["$ref"].startswith("#/")
    assert outer["example"] == {"$ref": "inner.yaml"}
    assert outer["default"] == {"$ref": "inner.yaml"}
    assert outer["enum"] == [{"$ref": "inner.yaml"}]
    assert outer["x-literal"] == {"$ref": "inner.yaml"}
    tool = Mapper(loaded).map_tools()[0]
    body = tool["inputSchema"]["properties"]["requestBody"]
    assert body["properties"]["item"]["type"] == "string"
    assert body["examples"] == [{"$ref": "inner.yaml"}]


@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("merge", [False, True])
def test_cyclic_yaml_aliases_are_rejected(
    tmp_path, monkeypatch, external, merge
) -> None:
    source = tmp_path / "openapi.yaml"
    bad = "x-cycle: &cycle {<<: *cycle}\n" if merge else "x-cycle: &cycle [*cycle]\n"
    if external:
        source.write_text(_SOURCE % "outer.yaml", encoding="utf-8")
        (tmp_path / "outer.yaml").write_text("type: object\n" + bad, encoding="utf-8")
        monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    else:
        source.write_text((_SOURCE % "#Entry") + bad, encoding="utf-8")
        monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    with pytest.raises(SpecLoaderError, match="Cyclic"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize("external", [False, True])
def test_yaml_alias_expansion_has_a_work_limit(tmp_path, monkeypatch, external) -> None:
    import openapi_to_mcp.adapters.document_reference_yaml as bounded_yaml  # noqa: PLC0415

    source = tmp_path / "openapi.yaml"
    bomb = (
        "x-data:\n  item: &item [1, 2, 3, 4, 5]\n  many: ["
        + ", ".join(["*item"] * 20)
        + "]\n"
    )
    if external:
        source.write_text(_SOURCE % "outer.yaml", encoding="utf-8")
        (tmp_path / "outer.yaml").write_text("type: object\n" + bomb, encoding="utf-8")
        monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    else:
        source.write_text((_SOURCE % "#Entry") + bomb, encoding="utf-8")
        monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    monkeypatch.setattr(bounded_yaml, "_MAX_NODES", 90)
    with pytest.raises(SpecLoaderError, match="expansion exceeds the node limit"):
        SpecLoader(str(source)).load_and_validate()


@pytest.mark.parametrize("opt_in", [False, True])
def test_no_alias_large_scalar_data_is_not_charged_to_alias_budget(
    tmp_path, monkeypatch, opt_in
) -> None:
    import openapi_to_mcp.adapters.document_reference_yaml as bounded_yaml  # noqa: PLC0415

    source = tmp_path / "openapi.json"
    spec = {
        "openapi": "3.1.0",
        "info": {"title": "Large", "version": "1"},
        "paths": {},
        "x-data": {str(i): i for i in range(200)},
    }
    source.write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.setattr(bounded_yaml, "_MAX_NODES", 20)
    if opt_in:
        monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    else:
        monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    assert SpecLoader(str(source)).load_and_validate()["x-data"] == spec["x-data"]


@pytest.mark.parametrize("opt_in", [False, True])
def test_large_unrelated_data_is_not_charged_for_small_alias(
    tmp_path, monkeypatch, opt_in
) -> None:
    import openapi_to_mcp.adapters.document_reference_yaml as bounded_yaml  # noqa: PLC0415

    source = tmp_path / "openapi.yaml"
    source.write_text(
        (_SOURCE % "#Entry")
        + "x-data:\n"
        + "".join(f"  key{i}: {i}\n" for i in range(200)),
        encoding="utf-8",
    )
    monkeypatch.setattr(bounded_yaml, "_MAX_NODES", 20)
    if opt_in:
        monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    else:
        monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    assert len(SpecLoader(str(source)).load_and_validate()["x-data"]) == 200


@pytest.mark.parametrize("opt_in", [False, True])
def test_yaml_merge_example_remains_literal(tmp_path, monkeypatch, opt_in) -> None:
    source = tmp_path / "openapi.yaml"
    source.write_text(
        (_SOURCE % "#Entry").replace("example: *shared", "example: {<<: *shared}"),
        encoding="utf-8",
    )
    if opt_in:
        monkeypatch.setenv("OPENAPI_MCP_REFERENCE_ROOT", str(tmp_path))
    else:
        monkeypatch.delenv("OPENAPI_MCP_REFERENCE_ROOT", raising=False)
    loaded = SpecLoader(str(source)).load_and_validate()
    media = loaded["paths"]["/item"]["post"]["requestBody"]["content"][
        "application/json"
    ]
    assert media["schema"]["$ref"] == "#/components/schemas/Entry"
    assert media["example"] == {"$ref": "#Entry"}
