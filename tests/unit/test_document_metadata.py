"""Selected descriptions are data, and examples do not trigger external reads."""

from openapi_to_mcp.mapping.document_metadata import (
    document_metadata,
    example_metadata,
    operation_metadata,
)
from openapi_to_mcp.mapping.tool_examples import add_media_example


def test_metadata_requires_explicit_selection_and_scrubs_credentials() -> None:
    spec = {
        "info": {
            "title": "Demo",
            "version": "1",
            "contact": {"url": "https://u:p@example.org/help?token=private#x"},
        },
        "tags": [{"name": "a", "parent": "b", "kind": "nav"}],
        "x-settings": {"apiKey": "private", "note": "ordinary"},
        "x-secret": "private",
    }
    assert document_metadata(spec) == {}
    result = document_metadata(
        spec,
        fields=frozenset({"info", "tags"}),
        extension_names=frozenset({"x-settings", "x-secret"}),
    )
    assert result["info"]["contact"]["url"] == "https://example.org/help"
    assert result["tags"][0]["parent"] == "b"
    assert result["x-settings"] == {"apiKey": "[redacted]", "note": "ordinary"}
    assert "x-secret" not in result
    assert operation_metadata({"description": "<script>raw</script>"}) == {}
    assert (
        operation_metadata(
            {"description": "<script>raw</script>"}, fields=frozenset({"description"})
        )["description"]
        == "<script>raw</script>"
    )


def test_examples_distinguish_data_serialized_and_external_without_fetch() -> None:
    calls = []

    def resolve(ref: str) -> dict:
        calls.append(ref)
        raise AssertionError("external example reference was resolved")

    schema = {}
    add_media_example(
        {
            "examples": {
                "external": {"$ref": "https://example.org/ex"},
                "serialized": {"serializedValue": "a,b"},
                "data": {"dataValue": {"id": 1}},
            }
        },
        schema,
        resolve,
    )
    assert schema["examples"] == [{"id": 1}]
    assert not calls
    example = {
        "summary": "sample",
        "dataValue": {"id": 1},
        "serializedValue": "a,b",
        "externalValue": "https://u:p@example.org/ex?key=private",
    }
    assert example_metadata(example) == {
        "summary": "sample",
        "valueFields": ["dataValue", "serializedValue", "externalValue"],
    }
    details = example_metadata(example, include_values=True)
    assert details["serializedValue"] == "a,b"
    assert details["externalValue"] == "https://example.org/ex"


def test_serialized_only_does_not_become_validation_data() -> None:
    schema = {}
    add_media_example(
        {
            "examples": {
                "wire": {
                    "serializedValue": "1,2",
                    "externalValue": "https://example.org/raw",
                }
            }
        },
        schema,
        lambda _: {},
    )
    assert schema == {}
