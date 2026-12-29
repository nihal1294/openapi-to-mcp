"""Verify request labels match emitted bytes across generated transports."""

import json
from typing import TYPE_CHECKING, ClassVar

import pytest

from tests.integration import test_output_schema_transports as wire

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class Upstream(wire.Upstream):
    bodies: ClassVar[list[tuple[str, str, bytes]]] = []

    def do_POST(self) -> None:  # noqa: N802
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.bodies.append((self.path, self.headers["Content-Type"], data))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")


def _spec() -> dict:
    fields = {
        "note": {"type": "string"},
        "value": {"type": "string"},
        "file": {},
        "bundles": {
            "type": "array",
            "items": {
                "type": "array",
                "prefixItems": [{"type": "string"}],
                "items": False,
            },
        },
    }
    media = {
        "xml": (
            'application/xml; charset="UTF-8"',
            {"schema": {"type": "string", "xml": {"name": "note"}}},
        ),
        "json": ("application/json; charset=UTF-8", {"schema": {"type": "string"}}),
        "text": ("text/plain; charset=utf-8", {"schema": {"type": "string"}}),
        "form": (
            "application/x-www-form-urlencoded; charset=utf-8",
            {"schema": {"type": "object", "properties": {"note": {"type": "string"}}}},
        ),
        "sequence": (
            "application/x-ndjson; charset=utf-8",
            {"itemSchema": {"type": "string"}},
        ),
        "binary": (
            'application/octet-stream; profile="opaque"; charset=iso-8859-1',
            {"schema": {}},
        ),
        "multipart": (
            "multipart/form-data",
            {
                "schema": {"type": "object", "properties": fields},
                "encoding": {
                    "note": {"contentType": 'text/plain; charset="UTF-8"'},
                    "value": {"contentType": "application/json; charset=UTF-8"},
                    "file": {
                        "contentType": 'image/png; profile="a;b"; charset=iso-8859-1'
                    },
                    "bundles": {
                        "contentType": "multipart/mixed",
                        "prefixEncoding": [
                            {"contentType": "application/json; charset=UTF-8"}
                        ],
                    },
                },
            },
        ),
    }
    return {
        "openapi": "3.2.1",
        "info": {"title": "Request charset", "version": "1"},
        "paths": {
            f"/{name}": {
                "post": {
                    "operationId": name,
                    "requestBody": {"required": True, "content": {content_type: body}},
                    "responses": {"200": {"description": "ok"}},
                }
            }
            for name, (content_type, body) in media.items()
        },
    }


def _exercise(rpc: Callable[[str, dict], dict]) -> None:
    Upstream.bodies.clear()
    for name, body in (
        ("xml", "café"),
        ("json", "café"),
        ("text", "café"),
        ("form", {"note": "café"}),
        ("sequence", ["café"]),
        ("binary", {"base64": "/wA="}),
        (
            "multipart",
            {
                "note": "café",
                "value": 'a"b',
                "file": {"base64": "/wA="},
                "bundles": [["café"]],
            },
        ),
    ):
        result = rpc("tools/call", {"name": name, "arguments": {"requestBody": body}})
        assert not result.get("isError", False), result
    payloads = {
        path: (content_type, body) for path, content_type, body in Upstream.bodies
    }
    assert payloads["/xml"] == (
        'application/xml; charset="UTF-8"',
        "<note>café</note>".encode(),
    )
    assert payloads["/json"] == (
        "application/json; charset=UTF-8",
        json.dumps("café", ensure_ascii=False).encode(),
    )
    assert payloads["/text"] == ("text/plain; charset=utf-8", "café".encode())
    assert payloads["/form"] == (
        "application/x-www-form-urlencoded; charset=utf-8",
        b"note=caf%C3%A9",
    )
    assert payloads["/sequence"] == (
        "application/x-ndjson; charset=utf-8",
        '"café"\n'.encode(),
    )
    assert payloads["/binary"] == (
        'application/octet-stream; profile="opaque"; charset=iso-8859-1',
        b"\xff\x00",
    )
    multipart = payloads["/multipart"][1]
    assert (
        b'Content-Type: text/plain; charset="UTF-8"\r\n\r\ncaf\xc3\xa9\r\n' in multipart
    )
    assert (
        b'Content-Type: application/json; charset=UTF-8\r\n\r\n"a\\"b"\r\n' in multipart
    )
    assert (
        b'Content-Type: image/png; profile="a;b"; charset=iso-8859-1\r\n\r\n\xff\x00\r\n'
        in multipart
    )


@pytest.fixture(params=["stdio", "streamable-http"])
def project(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, str]:
    return wire.build_transport(request.param, tmp_path_factory, _spec())


def test_request_charsets_on_wire(project: tuple[Path, str]) -> None:
    wire.exercise_transport(project, Upstream, _exercise)
