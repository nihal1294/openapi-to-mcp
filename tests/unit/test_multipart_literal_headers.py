"""Fixed multipart part headers cannot discard schema assertions."""

from copy import deepcopy

import pytest

from openapi_to_mcp.common.multipart import MultipartError, normalize_multipart
from openapi_to_mcp.common.openapi_compatibility import openapi_operation_findings
from openapi_to_mcp.common.operations import iter_operations


def document(schema: dict) -> dict:
    return {
        "openapi": "3.2.1",
        "paths": {
            "/send": {
                "post": {
                    "operationId": "send",
                    "requestBody": {
                        "content": {
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"part": {"type": "string"}},
                                },
                                "encoding": {
                                    "part": {"headers": {"X-Fixed": {"schema": schema}}}
                                },
                            }
                        }
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }


@pytest.mark.parametrize(
    "assertion",
    [
        {"pattern": "^y$"},
        {"enum": ["y"]},
        {"minLength": 2},
        {"maxLength": 0},
        {"allOf": [{"const": "y"}]},
        {"not": {"const": "x"}},
        {"format": "uuid"},
    ],
)
def test_conflicting_header_assertions_are_diagnosed(assertion: dict) -> None:
    spec = document({"type": "string", "const": "x", **assertion})
    media = spec["paths"]["/send"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]
    with pytest.raises(MultipartError, match=r"header schema.*unsupported assertions"):
        normalize_multipart(spec, media)
    findings = openapi_operation_findings(
        spec, iter_operations(spec)[0], for_doctor=True
    )
    assert len(findings) == 1
    assert findings[0].field == "requestBody"
    assert "unsupported assertions" in findings[0].guidance


def test_header_schema_annotations_and_pure_refs_are_supported() -> None:
    spec = document({"$ref": "#/components/schemas/A"})
    spec["components"] = {
        "schemas": {
            "A": {"$ref": "#/components/schemas/B"},
            "B": {
                "type": "string",
                "const": "x",
                "description": "fixed",
                "examples": ["x"],
                "deprecated": False,
            },
        }
    }
    original = deepcopy(spec)
    media = spec["paths"]["/send"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]
    _, meta = normalize_multipart(spec, media)
    assert meta["fields"]["part"]["headers"] == {"X-Fixed": "x"}
    assert spec == original


@pytest.mark.parametrize("at_root", [True, False])
def test_header_reference_chain_cannot_discard_siblings(at_root: bool) -> None:  # noqa: FBT001
    spec = document({"$ref": "#/components/schemas/A"})
    spec["components"] = {
        "schemas": {
            "A": {"$ref": "#/components/schemas/B"},
            "B": {"type": "string", "const": "x"},
        }
    }
    media = spec["paths"]["/send"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]
    header_schema = media["encoding"]["part"]["headers"]["X-Fixed"]["schema"]
    (header_schema if at_root else spec["components"]["schemas"]["A"])["pattern"] = (
        "^y$"
    )
    with pytest.raises(MultipartError, match="reference"):
        normalize_multipart(spec, media)


def test_header_object_reference_cannot_discard_schema_override() -> None:
    spec = document({"type": "string", "const": "x"})
    spec["components"] = {
        "headers": {"Fixed": {"schema": {"type": "string", "const": "x"}}}
    }
    media = spec["paths"]["/send"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]
    media["encoding"]["part"]["headers"]["X-Fixed"] = {
        "$ref": "#/components/headers/Fixed",
        "schema": {"type": "string", "const": "y"},
    }
    with pytest.raises(MultipartError, match="reference"):
        normalize_multipart(spec, media)


@pytest.mark.parametrize(
    "header_name",
    [
        "Content-Transfer-Encoding",
        "content-transfer-encoding",
        "CONTENT-TRANSFER-ENCODING",
    ],
)
def test_explicit_transfer_encoding_is_reserved(header_name: str) -> None:
    spec = document({"type": "string", "const": "base64"})
    media = spec["paths"]["/send"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]
    media["schema"]["properties"]["part"] = {}
    media["encoding"]["part"]["headers"] = {
        header_name: {"schema": {"type": "string", "const": "base64"}}
    }
    with pytest.raises(MultipartError, match="Unsupported part header name"):
        normalize_multipart(spec, media)
    findings = openapi_operation_findings(
        spec, iter_operations(spec)[0], for_doctor=True
    )
    assert "Unsupported part header name" in findings[0].guidance


def test_duplicate_part_headers_are_rejected_case_insensitively() -> None:
    spec = document({"type": "string", "const": "x"})
    media = spec["paths"]["/send"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]
    headers = media["encoding"]["part"]["headers"]
    headers["x-fixed"] = {"schema": {"type": "string", "const": "x"}}
    with pytest.raises(MultipartError, match="Duplicate part header"):
        normalize_multipart(spec, media)
