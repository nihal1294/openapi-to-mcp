"""Invalid Path Items respect mapping policy across entry points."""

import json

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from openapi_to_mcp.common.exceptions import MappingError
from openapi_to_mcp.doctor import DoctorAnalyzer
from openapi_to_mcp.mapping.mapper import Mapper


def _spec() -> dict:
    return {
        "openapi": "3.2.0",
        "info": {"title": "Path Item errors", "version": "1"},
        "servers": [{"url": "https://example.invalid"}],
        "paths": {
            "/good-before": {
                "get": {
                    "operationId": "before",
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/bad": {
                "$ref": "#/components/pathItems/Shared",
                "get": {"responses": {"200": {"description": "OK"}}},
            },
            "/good-after": {
                "get": {
                    "operationId": "after",
                    "responses": {"200": {"description": "OK"}},
                }
            },
        },
        "components": {
            "pathItems": {
                "Shared": {"get": {"responses": {"200": {"description": "OK"}}}}
            }
        },
    }


@pytest.mark.parametrize(("strict", "mode"), [(False, None), (True, "skip")])
def test_mapper_skips_bad_path_and_keeps_other_tools(strict, mode) -> None:
    trace = []
    mapper = Mapper(_spec(), strict=strict, on_mapping_error=mode, trace=trace)
    assert [tool["name"] for tool in mapper.map_tools()] == ["before", "after"]
    report = mapper.get_report()
    assert report["skipped_operations"][0]["path"] == "/bad"
    assert "Conflicting Path Item" in report["skipped_operations"][0]["reason"]
    assert [row["path"] for row in trace] == ["/good-before", "/bad", "/good-after"]
    assert trace[1]["status"] == "skipped"
    assert "Conflicting Path Item" in trace[1]["skip_reason"]


def test_mapper_strict_fails_on_bad_path() -> None:
    with pytest.raises(MappingError, match="Conflicting Path Item"):
        Mapper(_spec()).map_tools()
    with pytest.raises(MappingError, match="Conflicting Path Item"):
        Mapper(_spec(), strict=False, on_mapping_error="fail").map_tools()


def test_doctor_reports_path_and_checks_other_operations() -> None:
    report = DoctorAnalyzer(_spec()).analyze("fixture")
    issues = report.to_dict()["issues"]
    assert any(
        item["code"] == "path_item_reference" and item["location"] == "paths./bad"
        for item in issues
    )
    assert not any(item["code"] == "no_http_operations" for item in issues)


def test_preview_skips_but_diff_fails_conservatively(tmp_path) -> None:
    path = tmp_path / "openapi.json"
    path.write_text(json.dumps(_spec()), encoding="utf-8")
    runner = CliRunner()
    preview = runner.invoke(
        cli,
        ["preview", "-o", str(path), "--on-mapping-error", "skip", "--format", "json"],
    )
    assert preview.exit_code == 0, preview.output
    report = json.loads(preview.stdout)
    assert len(report["tools"]) == 2
    assert report["skipped_operations"][0]["path"] == "/bad"
    doctor = runner.invoke(cli, ["doctor", "-o", str(path), "--format", "json"])
    assert doctor.exit_code == 3
    doctor_report = json.loads(doctor.stdout)
    assert any(
        issue["code"] == "path_item_reference" for issue in doctor_report["issues"]
    )
    diff = runner.invoke(
        cli, ["diff", "-b", str(path), "-a", str(path), "--format", "json"]
    )
    assert diff.exit_code != 0
    assert "Conflicting" in diff.output
    assert "/bad" in diff.output
