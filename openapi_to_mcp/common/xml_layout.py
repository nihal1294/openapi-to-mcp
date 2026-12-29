"""Validate XML field identities and namespaces."""

import re
from typing import Any
from urllib.parse import unquote


class XmlCodecError(ValueError):
    """The XML layout cannot be represented safely by the codec."""


def resolve_xml_reference(spec: dict[str, Any], ref: str) -> tuple[dict[str, Any], str]:
    """Resolve exactly one local reference, validating URI and pointer escapes."""
    if re.search(r"%(?![0-9a-fA-F]{2})", ref):
        raise XmlCodecError("Invalid XML reference escape.")
    try:
        parts = unquote(ref[2:], encoding="utf-8", errors="strict").split("/")
    except UnicodeDecodeError as exc:
        raise XmlCodecError("Invalid XML reference encoding.") from exc
    current: object = spec
    name = ""
    for raw in parts:
        if re.search(r"~(?![01])", raw):
            raise XmlCodecError("Invalid XML reference pointer escape.")
        name = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            current = current.get(name)
        elif (
            isinstance(current, list)
            and name.isascii()
            and name.isdecimal()
            and (name == "0" or not name.startswith("0"))
        ):
            index = int(name)
            current = current[index] if index < len(current) else None
        else:
            current = None
    if not isinstance(current, dict):
        raise XmlCodecError("XML reference could not be resolved.")
    return current, name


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
