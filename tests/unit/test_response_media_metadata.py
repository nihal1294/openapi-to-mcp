"""Response metadata remains tied to documented status and media."""

from openapi_to_mcp.mapping.response_media import (
    map_response_headers,
    map_response_media,
)


def test_response_media_resolves_local_response_and_media() -> None:
    spec = {
        "openapi": "3.2.1",
        "components": {
            "responses": {
                "Stream": {
                    "content": {
                        "application/x-ndjson": {"$ref": "#/components/mediaTypes/Rows"}
                    }
                }
            },
            "mediaTypes": {
                "Rows": {
                    "itemSchema": {
                        "type": "object",
                        "properties": {"id": {"type": "integer"}},
                    }
                }
            },
        },
    }
    operation = {
        "responses": {
            "200": {"$ref": "#/components/responses/Stream"},
            "404": {"content": {"application/json": {}}},
        }
    }
    result = map_response_media(operation, spec)
    assert len(result) == 1
    assert result[0]["status"] == "200"
    assert result[0]["mediaType"] == "application/x-ndjson"
    assert result[0]["itemSchema"]["properties"]["id"]["type"] == "integer"


def test_response_media_omits_wildcards_and_unresolved_references() -> None:
    operation = {
        "responses": {
            "200": {
                "content": {
                    "application/*": {},
                    "application/xml": {"$ref": "https://example.invalid/media"},
                }
            }
        }
    }
    assert map_response_media(operation, {"openapi": "3.2.1"}) == [
        {"status": "200", "mediaType": ""}
    ]


def test_response_headers_are_opt_in_case_insensitive_and_safe() -> None:
    assert map_response_headers(
        {
            "x-mcp-response-headers": [
                "ETag",
                "etag",
                "Set-Cookie",
                "Authorization",
                "Last-Modified",
                5,
            ]
        }
    ) == ["etag", "last-modified"]
    assert map_response_headers({"x-mcp-response-headers": "etag"}) == []


def test_xml_requires_explicit_media_opt_in() -> None:
    schema = {
        "type": "object",
        "xml": {"name": "item"},
        "properties": {"name": {"type": "string"}},
    }
    operation = {
        "responses": {
            "200": {
                "content": {
                    "application/xml": {"schema": schema},
                    "text/xml": {"schema": schema, "x-mcp-xml": True},
                }
            }
        }
    }
    entries = map_response_media(operation, {"openapi": "3.2.1"})
    assert "xml" not in entries[0]
    assert entries[1]["xml"]["name"] == "item"


def test_unsupported_stream_schema_is_reported_without_dropping_media() -> None:
    operation = {
        "responses": {
            "200": {
                "content": {
                    "application/x-ndjson": {
                        "itemSchema": {"type": "object", "customAssertion": True}
                    }
                }
            }
        }
    }
    entries = map_response_media(operation, {"openapi": "3.2.1"})
    assert entries == [
        {
            "status": "200",
            "mediaType": "application/x-ndjson",
            "itemSchemaUnsupported": True,
        }
    ]


def test_exact_status_survives_unsupported_content_and_missing_response_ref() -> None:
    operation = {
        "responses": {
            "200": {"content": {"application/*": {}}},
            "201": {"$ref": "#/missing"},
            "2XX": {"content": {"application/xml": {}}},
            "default": {"content": {"application/json": {}}},
        }
    }
    assert map_response_media(operation, {"openapi": "3.2.1"}) == [
        {"status": "200", "mediaType": ""},
        {"status": "201", "mediaType": ""},
        {"status": "2XX", "mediaType": "application/xml"},
        {"status": "default", "mediaType": "application/json"},
    ]
