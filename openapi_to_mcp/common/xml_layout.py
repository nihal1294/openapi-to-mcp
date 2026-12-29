"""Validate XML field identities and namespaces."""

from typing import Any


class XmlCodecError(ValueError):
    """The XML layout cannot be represented safely by the codec."""


def validate_xml_fields(
    fields: dict[str, Any], prefix: str | None, namespace: str | None
) -> None:
    """Reject collisions that cannot be decoded or serialized safely."""
    signatures: set[tuple[str, str | None, str | None]] = set()
    prefixes: dict[str, str | None] = {prefix: namespace} if prefix else {}
    for field in fields.values():
        target = (
            field["items"]
            if field["kind"] == "array" and field["node"] == "none"
            else field
        )
        if target["node"] == "attribute" and target["prefix"]:
            field_prefix = target["prefix"]
            if (
                field_prefix in prefixes
                and prefixes[field_prefix] != target["namespace"]
            ):
                raise XmlCodecError(
                    "XML prefixes on one element must identify one namespace."
                )
            prefixes[field_prefix] = target["namespace"]
        signature = (target["node"], target["namespace"], target["name"])
        if signature in signatures or (
            target["node"] in {"text", "cdata"}
            and any(s[0] in {"text", "cdata"} for s in signatures)
        ):
            raise XmlCodecError("Ambiguous XML properties.")
        signatures.add(signature)
