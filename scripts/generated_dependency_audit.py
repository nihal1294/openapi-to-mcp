"""Manifest and advisory contracts for auditing generated npm dependencies."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_TEMPLATES = Path(__file__).resolve().parents[1] / "openapi_to_mcp/templates"
_SDK_PACKAGES = {"@modelcontextprotocol/server", "@modelcontextprotocol/node"}
_AUDIT_REPORT_VERSION = 2
_STABLE_FLOOR = re.compile(r"[\^~]?(\d+\.\d+\.\d+)")


def render_manifest(
    transport: str, validation: str, telemetry: str = "off"
) -> dict[str, Any]:
    """Render the production manifest template without executable scripts."""
    environment = Environment(
        loader=FileSystemLoader(_TEMPLATES),
        undefined=StrictUndefined,
        autoescape=False,  # noqa: S701 - JSON template, not HTML
    )
    manifest = json.loads(
        environment.get_template("package.json.j2").render(
            server_name="generated-dependency-audit",
            server_version="0.0.0",
            transport=transport,
            telemetry=telemetry,
            runtime_validation=validation,
        )
    )
    manifest.pop("scripts", None)
    return manifest


def _minimum_version(name: str, version: object) -> str:
    match = _STABLE_FLOOR.fullmatch(version) if isinstance(version, str) else None
    if match is None:
        raise ValueError(f"Unsupported version range for {name}: {version}")
    return match.group(1)


def minimum_sdk_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Pin declared SDK minimums so fresh resolution cannot hide unsafe floors."""
    minimum = copy.deepcopy(manifest)
    dependencies = minimum.get("dependencies", {})
    for name in _SDK_PACKAGES & dependencies.keys():
        dependencies[name] = _minimum_version(name, dependencies[name])
    return minimum


def _pin_overrides(overrides: dict[str, Any]) -> None:
    for name, value in overrides.items():
        if isinstance(value, dict):
            _pin_overrides(value)
        else:
            overrides[name] = _minimum_version(name, value)


def minimum_dependency_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Exercise the lowest declared runtime, development and override versions."""
    minimum = copy.deepcopy(manifest)
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        for name, version in minimum.get(section, {}).items():
            minimum[section][name] = _minimum_version(name, version)
    _pin_overrides(minimum.get("overrides", {}))
    return minimum


def audit_findings(
    report: dict[str, Any], lock: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return actionable findings, rejecting errors and unknown npm report schemas."""
    vulnerabilities = report.get("vulnerabilities")
    if (
        "error" in report
        or report.get("auditReportVersion") != _AUDIT_REPORT_VERSION
        or not isinstance(vulnerabilities, dict)
    ):
        raise ValueError(
            f"Unsupported or failed npm audit report: {report.get('error', {})}"
        )
    packages = lock.get("packages", {})
    findings = []
    for name, vulnerability in sorted(vulnerabilities.items()):
        findings.append(
            {
                "package": name,
                "severity": vulnerability["severity"],
                "installed": sorted(
                    {
                        packages[node]["version"]
                        for node in vulnerability.get("nodes", [])
                        if node in packages and "version" in packages[node]
                    }
                ),
                "affected": vulnerability.get("range", "unknown"),
                "advisories": [
                    {"title": item["title"], "url": item["url"]}
                    for item in vulnerability.get("via", [])
                    if isinstance(item, dict)
                ],
                "fix": vulnerability.get("fixAvailable", False),
            }
        )
    return findings
