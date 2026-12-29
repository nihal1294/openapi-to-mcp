"""Metadata preview remains opt-in and does not expose example contents."""

import json

from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from openapi_to_mcp.commands.preview import _metadata_report


def test_preview_metadata_is_opt_in(tmp_path) -> None:
    spec = {
        "openapi": "3.2.0",
        "info": {"title": "Demo", "version": "1"},
        "x-sample": {"password": "dont-print"},
        "components": {"examples": {"sample": {"serializedValue": "dont-print"}}},
        "paths": {
            "/a": {
                "get": {
                    "operationId": "one",
                    "summary": "Read one",
                    "parameters": [
                        {
                            "name": "q",
                            "in": "query",
                            "schema": {"type": "string"},
                            "examples": {
                                "sample": {"$ref": "#/components/examples/sample"}
                            },
                        }
                    ],
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }
    path = tmp_path / "api.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    runner = CliRunner()
    normal = runner.invoke(cli, ["preview", "-o", str(path), "--format", "json"])
    assert normal.exit_code == 0, normal.output
    assert "document_metadata" not in json.loads(normal.output)
    result = runner.invoke(
        cli,
        [
            "preview",
            "-o",
            str(path),
            "--format",
            "json",
            "--include-document-metadata",
            "--include-example-metadata",
            "--metadata-extension",
            "x-sample",
        ],
    )
    assert result.exit_code == 0, result.output
    metadata = json.loads(result.output)["document_metadata"]
    assert metadata["info"]["title"] == "Demo"
    assert metadata["operations"][0]["metadata"]["summary"] == "Read one"
    assert metadata["x-sample"]["password"] == "[redacted]"  # noqa: S105
    assert metadata["examples"]["sample"]["valueFields"] == ["serializedValue"]
    assert "dont-print" not in result.output


def test_example_descriptors_respect_selected_operations() -> None:
    spec = {
        "tags": [{"name": "visible"}, {"name": "hidden", "description": "private"}],
        "components": {
            "examples": {"visible": {"dataValue": 1}, "hidden": {"summary": "private"}}
        },
        "paths": {
            "/a": {
                "get": {
                    "tags": ["visible"],
                    "examples": {"a": {"$ref": "#/components/examples/visible"}},
                }
            },
            "/b": {
                "get": {
                    "tags": ["hidden"],
                    "examples": {"b": {"$ref": "#/components/examples/hidden"}},
                }
            },
        },
    }
    trace = [
        {"source_location": "paths./a.get", "status": "selected", "final_name": "a"},
        {"source_location": "paths./b.get", "status": "excluded"},
    ]
    metadata = _metadata_report(
        spec,
        trace,
        include_document_metadata=False,
        metadata_extension=(),
        include_example_metadata=True,
    )
    assert metadata["examples"] == {"visible": {"valueFields": ["dataValue"]}}
    metadata = _metadata_report(
        spec,
        trace,
        include_document_metadata=True,
        metadata_extension=(),
        include_example_metadata=True,
        policy_filtered=True,
    )
    assert metadata["tags"] == [{"name": "visible"}]
