"""Nullable multipart JSON parts retain their shape on both transports."""

from __future__ import annotations

from email import policy
from email.parser import BytesParser
from typing import TYPE_CHECKING, ClassVar

import pytest
from jsonschema import Draft202012Validator

from tests.integration import test_output_schema_transports as wire

if TYPE_CHECKING:
    from collections.abc import Callable


def document(version: str) -> dict:
    nullable = (
        {"type": "string", "nullable": True}
        if version.startswith("3.0")
        else {"type": ["string", "null"]}
    )
    properties = {
        "message": {"$ref": "#/components/schemas/Nullable"},
        "items": {"type": "array", "items": {"$ref": "#/components/schemas/Nullable"}},
    }
    encoding = {
        "message": {"contentType": "application/json"},
        "items": {"contentType": "application/json"},
    }
    if version.startswith("3.2"):
        properties["bundles"] = {
            "type": "array",
            "items": {
                "type": "array",
                "prefixItems": [{"$ref": "#/components/schemas/Nullable"}],
                "items": False,
            },
        }
        encoding["bundles"] = {
            "contentType": "multipart/mixed",
            "prefixEncoding": [{"contentType": "application/json"}],
        }
    return {
        "openapi": version,
        "info": {"title": "Nullable multipart", "version": "1"},
        "components": {
            "schemas": {
                "Nullable": nullable,
                "Root": {"$ref": "#/components/schemas/Actual"},
                "Actual": {
                    "type": "object",
                    "properties": properties,
                    "required": ["message", "items"],
                },
            }
        },
        "paths": {
            "/send": {
                "post": {
                    "operationId": "send",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "multipart/form-data": {
                                "schema": {"$ref": "#/components/schemas/Root"},
                                "encoding": encoding,
                            }
                        },
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }


class Upstream(wire.Upstream):
    bodies: ClassVar[list[tuple[str, bytes]]] = []

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.bodies.append((self.headers["Content-Type"], body))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")


@pytest.mark.parametrize("version", ["3.0.3", "3.1.0", "3.2.1"])
@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_nullable_json_parts_on_wire(
    version: str, transport: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    project = wire.build_transport(transport, tmp_path_factory, document(version))

    def exercise(rpc: Callable[[str, dict], dict]) -> None:
        Upstream.bodies.clear()
        value = {"message": None, "items": [None, "a"]}
        if version.startswith("3.2"):
            value["bundles"] = [[None]]
        schema = rpc("tools/list", {})["tools"][0]["inputSchema"]
        Draft202012Validator.check_schema(schema)
        assert Draft202012Validator(schema).is_valid({"requestBody": value})
        result = rpc(
            "tools/call", {"name": "send", "arguments": {"requestBody": value}}
        )
        assert not result.get("isError", False), result
        assert len(Upstream.bodies) == 1
        content_type, body = Upstream.bodies[0]
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + body
        )
        parts = list(message.iter_parts())
        assert [
            part.get_param("name", header="content-disposition") for part in parts[:3]
        ] == ["message", "items", "items"]
        assert [part.get_payload(decode=True) for part in parts[:3]] == [
            b"null",
            b"null",
            b'"a"',
        ]
        assert all(part.get_content_type() == "application/json" for part in parts[:3])
        if version.startswith("3.2"):
            nested = list(parts[3].iter_parts())
            assert len(nested) == 1
            assert nested[0].get_content_type() == "application/json"
            assert nested[0].get_payload(decode=True) == b"null"

    wire.exercise_transport(project, Upstream, exercise)
