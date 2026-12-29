"""Generated UTF-8 payloads cannot claim another request charset."""

import pytest

from openapi_to_mcp.common.multipart import normalize_multipart
from openapi_to_mcp.mapping.request_media import normalize_request_media


def _plan(media_type: str) -> tuple:
    essence = media_type.partition(";")[0].strip().lower()
    if essence in {"application/x-ndjson", "application/json-seq"}:
        media = {"itemSchema": {"type": "string"}}
    elif essence.endswith("xml"):
        media = {"schema": {"type": "string", "xml": {"name": "item"}}}
    elif essence == "application/x-www-form-urlencoded":
        media = {
            "schema": {"type": "object", "properties": {"name": {"type": "string"}}}
        }
    else:
        media = {"schema": {"type": "string"}}
    return normalize_request_media(
        {"openapi": "3.2.1"}, {"required": True, "content": {media_type: media}}
    )


@pytest.mark.parametrize(
    "essence",
    [
        "application/xml",
        "application/vnd.item+xml",
        "application/json",
        "text/plain",
        "application/x-www-form-urlencoded",
        "application/x-ndjson",
        "application/json-seq",
    ],
)
@pytest.mark.parametrize(
    "charset",
    [
        "utf-16",
        '"iso-8859-1"',
        "",
        '"UTF-8',
        "UTF-8; charset=utf-8",
        "UTF-8; CHARSET=utf-16",
        "UTF-8; charset",
    ],
)
def test_incompatible_or_malformed_charset_rejected(essence: str, charset: str) -> None:
    with pytest.raises(ValueError, match=r"charset|parameter"):
        _plan(f"{essence}; charset={charset}")


@pytest.mark.parametrize("charset", ["utf-8", "UTF-8", '"UTF-8"', '"uTf-8"'])
def test_utf8_declaration_preserved(charset: str) -> None:
    name = f"application/xml; charset={charset}"
    _, metadata = _plan(name)
    assert metadata["content_type"] == name


def test_binary_media_keeps_non_utf8_parameters() -> None:
    name = 'application/octet-stream; profile="opaque"; charset=iso-8859-1'
    _, metadata = normalize_request_media(
        {"openapi": "3.2.1"}, {"content": {name: {"schema": {}}}}
    )
    assert metadata["content_type"] == name
    assert metadata["kind"] == "binary"


def _multipart(field: dict, part_type: str, **encoding: object) -> dict:
    return {
        "schema": {"type": "object", "properties": {"data": field}},
        "encoding": {"data": {"contentType": part_type, **encoding}},
    }


@pytest.mark.parametrize(
    "part_type",
    [
        "text/plain; charset=utf-16",
        'application/json; charset="broken',
        "text/plain; charset=utf-8; charset=utf-8",
    ],
)
def test_text_part_charset_rejected(part_type: str) -> None:
    with pytest.raises(ValueError, match=r"charset|parameter"):
        normalize_multipart(
            {"openapi": "3.2.1"}, _multipart({"type": "string"}, part_type)
        )


@pytest.mark.parametrize(
    "part_type", ['text/plain; charset="UTF-8"', "application/json; charset=utf-8"]
)
def test_utf8_part_charset_preserved(part_type: str) -> None:
    _, metadata = normalize_multipart(
        {"openapi": "3.2.1"}, _multipart({"type": "string"}, part_type)
    )
    assert metadata["fields"]["data"]["contentType"] == part_type


def test_binary_part_preserves_non_utf8_parameters() -> None:
    part_type = 'image/png; profile="photo"; charset=iso-8859-1'
    _, metadata = normalize_multipart({"openapi": "3.2.1"}, _multipart({}, part_type))
    assert metadata["fields"]["data"]["kind"] == "binary"
    assert metadata["fields"]["data"]["contentType"] == part_type


def test_styled_part_ignores_content_type_as_specified() -> None:
    _, metadata = normalize_multipart(
        {"openapi": "3.2.1"},
        _multipart({"type": "string"}, "text/plain; charset=utf-16", style="form"),
    )
    assert metadata["fields"]["data"]["contentType"] == "text/plain"


@pytest.mark.parametrize(
    "part_type", ['application/json; charset="UTF-8"', "text/plain; charset=utf-8"]
)
def test_urlencoded_field_utf8_charset(part_type: str) -> None:
    body = {
        "content": {
            "application/x-www-form-urlencoded": {
                "schema": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                },
                "encoding": {"value": {"contentType": part_type}},
            }
        }
    }
    _, metadata = normalize_request_media({"openapi": "3.2.1"}, body)
    assert (
        metadata["form"]["fields"]["value"]["contentType"]
        == part_type.partition(";")[0]
    )


def test_urlencoded_field_rejects_other_charsets() -> None:
    body = {
        "content": {
            "application/x-www-form-urlencoded": {
                "schema": {
                    "type": "object",
                    "properties": {"value": {"type": "string"}},
                },
                "encoding": {"value": {"contentType": "text/plain; charset=utf-16"}},
            }
        }
    }
    with pytest.raises(ValueError, match="charset"):
        normalize_request_media({"openapi": "3.2.1"}, body)


@pytest.mark.parametrize(("charset", "supported"), [("UTF-8", True), ("utf-16", False)])
def test_nested_multipart_charset(charset: str, supported: bool) -> None:  # noqa: FBT001
    part = {
        "type": "array",
        "items": {"type": "array", "prefixItems": [{"type": "string"}], "items": False},
    }
    source = _multipart(
        part,
        "multipart/mixed",
        prefixEncoding=[{"contentType": f"text/plain; charset={charset}"}],
    )
    if supported:
        _, metadata = normalize_multipart({"openapi": "3.2.1"}, source)
        assert (
            metadata["fields"]["data"]["item"]["prefix"][0]["contentType"]
            == f"text/plain; charset={charset}"
        )
    else:
        with pytest.raises(ValueError, match="charset"):
            normalize_multipart({"openapi": "3.2.1"}, source)
