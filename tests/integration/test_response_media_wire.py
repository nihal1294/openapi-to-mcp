"""Exercise explicitly documented response representations over both transports."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

from openapi_to_mcp.cli import cli
from tests.integration import test_output_schema_transports as wire

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _spec() -> dict:
    media = {
        "xml": {
            "application/xml": {
                "x-mcp-xml": True,
                "schema": {
                    "type": "object",
                    "xml": {"name": "item"},
                    "properties": {"name": {"type": "string", "enum": ["ok"]}},
                    "required": ["name"],
                },
            }
        },
        "json": {"application/json": {"schema": {"type": "object"}}},
        "image": {"image/png": {"schema": {"type": "string", "format": "binary"}}},
        "stream": {
            "application/x-ndjson": {
                "itemSchema": {
                    "type": "object",
                    "properties": {"id": {"type": "integer"}},
                    "required": ["id"],
                }
            }
        },
    }
    media["anyItem"] = {"application/x-ndjson": {"itemSchema": True}}
    media["noItem"] = {"application/x-ndjson": {"itemSchema": False}}
    item_schema = media["stream"]["application/x-ndjson"]["itemSchema"]
    media["sequence"] = {"application/json-seq": {"itemSchema": item_schema}}
    media["events"] = {"text/event-stream": {"itemSchema": item_schema}}
    paths = {
        f"/{name}": {
            "get": {
                "operationId": name,
                "x-mcp-response-headers": ["ETag", "set-cookie"],
                "responses": {"200": {"description": "ok", "content": content}},
            }
        }
        for name, content in media.items()
    }
    paths["/route"] = {
        "get": {
            "operationId": "route",
            "responses": {
                "200": {
                    "description": "wildcard media",
                    "content": {"application/*": {}},
                },
                "2XX": {"description": "xml", "content": media["xml"]},
                "default": {"description": "xml fallback", "content": media["xml"]},
            },
        }
    }
    return {
        "openapi": "3.2.1",
        "info": {"title": "Media wire", "version": "1"},
        "paths": paths,
    }


class Upstream(wire.Upstream):
    invalid = False
    oversized = False
    route_status = 200
    xml_payload: bytes | None = None
    xml_content_type = "application/xml"
    bad_stream_encoding = False

    def do_GET(self) -> None:  # noqa: N802
        self.send_response(self.route_status if self.path == "/route" else 200)
        self.send_header("ETag", '"tag"')
        self.send_header("Set-Cookie", "secret=do-not-copy")
        if self.path in ("/xml", "/route"):
            self.send_header("Content-Type", self.xml_content_type)
            payload = (
                self.xml_payload
                if self.xml_payload is not None
                else (b"<item>" if self.invalid else b"<item><name>ok</name></item>")
            )
        elif self.path == "/json":
            self.send_header("Content-Type", "application/json")
            payload = b'{"name":"\xff"}'
        elif self.path == "/image":
            self.send_header("Content-Type", "image/png")
            payload = b"\x89PNG\x00\xff"
        elif self.path == "/sequence":
            self.send_header("Content-Type", "application/json-seq")
            payload = b'\x1e{"id":"bad"}\n' if self.invalid else b'\x1e{"id":1}\n'
        elif self.path == "/events":
            self.send_header("Content-Type", "text/event-stream")
            payload = (
                b'data: {"id":"bad"}\n\n'
                if self.invalid
                else b'id: 1\nevent: update\ndata: {"id":1}\n\n'
            )
        else:
            self.send_header("Content-Type", "application/x-ndjson")
            payload = b'{"id":"bad"}\n' if self.invalid else b'{"id":1}\n{"id":2}\n'
            if self.bad_stream_encoding:
                payload = b'{"id":1,"bad":"\xff"}\n'
            if self.oversized:
                payload = b'{"id":1,"filler":"' + b"x" * 70000 + b'"}\n'
        self.end_headers()
        self.wfile.write(payload)


def _check_xml_fallback(call: Callable[[str], dict]) -> None:
    for content_type, payload, expected in (
        (
            "application/xml; charset=iso-8859-1",
            b"<item><name>caf\xe9</name></item>",
            "<item><name>café</name></item>",
        ),
        (
            'application/xml; charset="ISO-8859-1"',
            b"<item><name>caf\xe9</name></item>",
            "<item><name>café</name></item>",
        ),
        (
            "application/xml; charset=iso-8859-1",
            b"<item><name>ok</name></item>",
            "<item><name>ok</name></item>",
        ),
        (
            "application/xml; charset=unknown-charset",
            b"<item>\xff</item>",
            "<item>�</item>",
        ),
        ("application/xml", b"<item>\xff</item>", "<item>�</item>"),
        (
            "application/xml; charset=utf-8; charset=iso-8859-1",
            b"<item><name>ok</name></item>",
            "<item><name>ok</name></item>",
        ),
        (
            "application/xml; charset=utf-16le",
            "<item><name>café</name></item>".encode("utf-16le"),
            "<item><name>café</name></item>",
        ),
        (
            "application/xml",
            b'<?xml version="1.0" encoding="iso-8859-1"?><item><name>caf\xe9</name></item>',
            '<?xml version="1.0" encoding="iso-8859-1"?><item><name>café</name></item>',
        ),
        (
            "application/xml",
            b"\xff\xfe" + "<item><name>ok</name></item>".encode("utf-16le"),
            "<item><name>ok</name></item>",
        ),
        (
            "application/xml",
            b'<?xml version="1.0" encoding="iso-8859-1"?><item><name>ok</name></item>',
            '<?xml version="1.0" encoding="iso-8859-1"?><item><name>ok</name></item>',
        ),
    ):
        Upstream.xml_content_type = content_type
        Upstream.xml_payload = payload
        try:
            result = call("xml")
            assert not result.get("isError", False)
            assert "structuredContent" not in result
            assert result["content"][0]["text"] == expected
        finally:
            Upstream.xml_content_type = "application/xml"
            Upstream.xml_payload = None


def _exercise(rpc: Callable[[str, dict], dict]) -> None:
    def call(name: str) -> dict:
        return rpc("tools/call", {"name": name, "arguments": {}})

    _check_xml_fallback(call)
    assert not call("anyItem").get("isError", False)
    assert call("noItem")["isError"] is True
    assert call("json")["isError"] is True
    Upstream.bad_stream_encoding = True
    try:
        assert call("stream")["isError"] is True
    finally:
        Upstream.bad_stream_encoding = False
    xml = call("xml")
    assert xml["structuredContent"] == {"name": "ok"}
    assert xml["_meta"]["responseHeaders"] == {"etag": '"tag"'}
    route = call("route")
    assert "structuredContent" not in route
    Upstream.route_status = 201
    try:
        assert call("route")["structuredContent"] == {"name": "ok"}
    finally:
        Upstream.route_status = 200
    for payload in (b"<item/>", b"<item><name>wrong</name></item>"):
        Upstream.xml_payload = payload
        try:
            rejected = call("xml")
            assert "structuredContent" not in rejected
            assert rejected["content"][0]["text"] == payload.decode()
        finally:
            Upstream.xml_payload = None
    image = call("image")
    assert image["content"][0] == {
        "type": "image",
        "data": "iVBORwD/",
        "mimeType": "image/png",
    }
    for name in ("stream", "sequence", "events"):
        valid = call(name)
        assert not valid.get("isError", False)
        assert '"id":1' in valid["content"][0]["text"]
    Upstream.oversized = True
    try:
        assert call("stream")["isError"] is True
    finally:
        Upstream.oversized = False
    Upstream.invalid = True
    try:
        malformed_xml = call("xml")
        assert "structuredContent" not in malformed_xml
        assert malformed_xml["content"][0]["text"] == "<item>"
        for name in ("stream", "sequence", "events"):
            assert call(name)["isError"] is True
    finally:
        Upstream.invalid = False


@pytest.fixture(params=["stdio", "streamable-http"])
def project(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, str]:
    return wire.build_transport(request.param, tmp_path_factory, _spec())


def test_response_media_wire(project: tuple[Path, str]) -> None:
    wire.exercise_transport(project, Upstream, _exercise)


@pytest.fixture(params=["stdio", "streamable-http"])
def project_without_validation(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, str]:
    root = tmp_path_factory.mktemp("response-validation-none")
    spec = root / "spec.json"
    spec.write_text(json.dumps(_spec()), encoding="utf-8")
    output = root / "generated"
    result = CliRunner().invoke(
        cli,
        [
            "generate",
            "-o",
            str(spec),
            "--output-dir",
            str(output),
            "--transport",
            request.param,
            "--runtime-validation",
            "none",
        ],
    )
    assert result.exit_code == 0, result.output
    npm = shutil.which("npm")
    assert npm is not None
    for args in (
        ["install", "--ignore-scripts", "--no-audit", "--no-fund"],
        ["run", "build"],
    ):
        run = subprocess.run(  # noqa: S603
            [npm, *args],
            cwd=output,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert run.returncode == 0, run.stdout + run.stderr
    return output, request.param


def test_xml_without_validation_remains_text(
    project_without_validation: tuple[Path, str],
) -> None:
    def exercise(rpc: Callable[[str, dict], dict]) -> None:
        def call(name: str) -> dict:
            return rpc("tools/call", {"name": name, "arguments": {}})

        _check_xml_fallback(call)
        assert call("json")["isError"] is True
        result = call("xml")
        assert "structuredContent" not in result
        assert result["content"][0]["text"] == "<item><name>ok</name></item>"

    wire.exercise_transport(project_without_validation, Upstream, exercise)
