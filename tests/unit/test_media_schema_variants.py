"""JSON Schema equivalents project consistently across request and response media."""

import pytest
from jsonschema import Draft202012Validator

from openapi_to_mcp.mapping.request_media import normalize_request_media
from openapi_to_mcp.mapping.response_media import map_response_media


@pytest.mark.parametrize(
    "kind",
    [
        "application/x-ndjson",
        "application/ndjson",
        "application/json-seq",
        "text/event-stream",
    ],
)
@pytest.mark.parametrize("source", [True, False])
def test_boolean_items_maintain_the_source_constraint(
    kind: str, *, source: bool
) -> None:
    operation = {"responses": {"200": {"content": {kind: {"itemSchema": source}}}}}
    (media,) = map_response_media(operation, {"openapi": "3.2.1"})
    assert "itemSchemaUnsupported" not in media
    projected = Draft202012Validator(media["itemSchema"])
    for item in [None, False, 0, "event", {"id": 1}, []]:
        assert projected.is_valid(item) is source


@pytest.mark.parametrize("version", ["3.1.2", "3.2.1"])
@pytest.mark.parametrize("via_ref", [True, False])
def test_singleton_string_arrays_are_plain_text(version: str, *, via_ref: bool) -> None:
    schema = {"type": ["string"], "minLength": 1}
    spec = {"openapi": version, "components": {"schemas": {"Text": schema}}}
    source = {"$ref": "#/components/schemas/Text"} if via_ref else schema
    body = {"content": {"text/plain": {"schema": source}}}
    projected, metadata = normalize_request_media(spec, body)
    assert metadata["content_type"] == "text/plain"
    validator = Draft202012Validator(projected)
    assert validator.is_valid("ok")
    assert not validator.is_valid("")
    assert not validator.is_valid(123)


@pytest.mark.parametrize("kind", [["string", "null"], ["string", "integer"], "array"])
def test_unsupported_text_values_are_rejected(kind: object) -> None:
    body = {"content": {"text/plain": {"schema": {"type": kind}}}}
    with pytest.raises(ValueError, match="string schema"):
        normalize_request_media({"openapi": "3.2.1"}, body)
