"""Verify multipart bytes sent by both generated transports."""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING, ClassVar

import pytest

from tests.integration import test_output_schema_transports as wire

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def _spec() -> dict:
    return {
        "openapi": "3.2.1",
        "info": {"title": "Multipart", "version": "1"},
        "paths": {
            "/upload": {
                "post": {
                    "operationId": "upload",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "note": {"type": "string"},
                                        "label": {"type": "string"},
                                        "styled": {"type": "string"},
                                        "encoded": {
                                            "type": "string",
                                            "contentEncoding": "base64",
                                        },
                                        "bundles": {
                                            "type": "array",
                                            "items": {
                                                "type": "array",
                                                "prefixItems": [{"type": "string"}, {}],
                                                "items": False,
                                            },
                                        },
                                        "files": {
                                            "type": "array",
                                            "items": {},
                                        },
                                    },
                                    "required": ["files"],
                                },
                                "encoding": {
                                    "label": {"contentType": "application/json"},
                                    "styled": {
                                        "style": "form",
                                        "contentType": "application/json",
                                        "allowReserved": True,
                                    },
                                    "bundles": {
                                        "contentType": "multipart/mixed",
                                        "prefixEncoding": [
                                            {},
                                            {"contentType": "image/png"},
                                        ],
                                    },
                                    "files": {
                                        "contentType": "image/png",
                                        "headers": {
                                            "X-Static": {
                                                "schema": {
                                                    "type": "string",
                                                    "const": "ok",
                                                }
                                            }
                                        },
                                    },
                                },
                            }
                        },
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }


class Upstream(wire.Upstream):
    bodies: ClassVar[list[tuple[str, bytes]]] = []

    def do_POST(self) -> None:  # noqa: N802
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.bodies.append((self.headers["Content-Type"], data))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")


def _exercise(rpc: Callable[[str, dict], dict]) -> None:
    Upstream.bodies.clear()
    inputs = {
        "note": "café",
        "label": 'a"b',
        "styled": "a&b/%",
        "encoded": "AAEC",
        "bundles": [["nested", {"base64": "/w=="}]],
        "files": [
            {
                "base64": base64.b64encode(b"\x00\xff\r\nA").decode(),
                "filename": "a.png",
            },
            {"base64": base64.b64encode(b"\x01\x02").decode(), "filename": "b.png"},
        ],
    }
    result = rpc("tools/call", {"name": "upload", "arguments": {"requestBody": inputs}})
    assert not result.get("isError", False), result
    assert len(Upstream.bodies) == 1
    content_type, body = Upstream.bodies[0]
    boundary = content_type.removeprefix("multipart/form-data; boundary=").encode()
    assert boundary
    assert content_type.startswith("multipart/form-data; boundary=")
    marker = b"Content-Type: multipart/mixed; boundary="
    nested_boundary = body.split(marker, 1)[1].split(b"\r\n", 1)[0]
    assert body == b"".join(
        [
            b"--"
            + boundary
            + b'\r\nContent-Disposition: form-data; name="note"\r\nContent-Type: text/plain\r\n\r\ncaf\xc3\xa9\r\n',
            b"--"
            + boundary
            + b'\r\nContent-Disposition: form-data; name="label"\r\nContent-Type: application/json\r\n\r\n"a\\"b"\r\n',
            b"--"
            + boundary
            + b'\r\nContent-Disposition: form-data; name="styled"\r\nContent-Type: text/plain\r\n\r\na&b/%\r\n',
            b"--"
            + boundary
            + b'\r\nContent-Disposition: form-data; name="encoded"\r\nContent-Type: application/octet-stream\r\nContent-Transfer-Encoding: base64\r\n\r\nAAEC\r\n',
            b"--"
            + boundary
            + b'\r\nContent-Disposition: form-data; name="bundles"\r\nContent-Type: multipart/mixed; boundary='
            + nested_boundary
            + b"\r\n\r\n",
            b"--" + nested_boundary + b"\r\nContent-Type: text/plain\r\n\r\nnested\r\n",
            b"--" + nested_boundary + b"\r\nContent-Type: image/png\r\n\r\n\xff\r\n",
            b"--" + nested_boundary + b"--\r\n\r\n",
            b"--"
            + boundary
            + b'\r\nContent-Disposition: form-data; name="files"; filename="a.png"\r\nContent-Type: image/png\r\nX-Static: ok\r\n\r\n\x00\xff\r\nA\r\n',
            b"--"
            + boundary
            + b'\r\nContent-Disposition: form-data; name="files"; filename="b.png"\r\nContent-Type: image/png\r\nX-Static: ok\r\n\r\n\x01\x02\r\n',
            b"--" + boundary + b"--\r\n",
        ]
    )
    for invalid in ({"base64": "!!!"}, {"base64": "YQ==", "filename": "../evil"}):
        result = rpc(
            "tools/call",
            {"name": "upload", "arguments": {"requestBody": {"files": [invalid]}}},
        )
        assert result.get("isError", False), result
    assert len(Upstream.bodies) == 1


@pytest.fixture(params=["stdio", "streamable-http"])
def project(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, str]:
    monkeypatch.setattr(wire, "_spec", _spec)
    monkeypatch.setattr(wire, "Upstream", Upstream)
    monkeypatch.setattr(wire, "_exercise", _exercise)
    return wire.project.__wrapped__(request, tmp_path_factory)


def test_multipart_on_wire(project: tuple[Path, str]) -> None:
    wire.test_output_schema_on_transport(project)
