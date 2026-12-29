"""Compile a bounded OpenAPI XML layout into runtime metadata."""

from __future__ import annotations

import re
from typing import Any

from openapi_to_mcp.common.form_media import FormMediaError, resolve_local
from openapi_to_mcp.common.xml_layout import XmlCodecError, validate_xml_fields

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
_KINDS = {"object", "array", "string", "integer", "number", "boolean"}
_MAX_DEPTH = 32
_MAX_NAME = 256
_MAX_NAMESPACE = 2048
_IRI = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:[^\x00-\x20<>\"{}|\\^`]*$")


def normalize_xml_schema(spec: dict[str, Any], schema: object) -> dict[str, Any]:  # noqa: C901, PLR0915
    """Return an explicit XML layout; reject ambiguous or unsupported layouts."""
    version = spec.get("openapi", "")
    modern = isinstance(version, str) and version.startswith(("3.1.", "3.2."))

    def compile_schema(  # noqa: C901, PLR0912, PLR0915
        value: object, inferred: str | None, depth: int, refs: frozenset[str]
    ) -> dict[str, Any]:
        if depth > _MAX_DEPTH or not isinstance(value, dict):
            raise XmlCodecError("XML schema is invalid or too deeply nested.")
        if "$ref" in value:
            ref = value["$ref"]
            if (
                set(value) != {"$ref"}
                or not isinstance(ref, str)
                or not ref.startswith("#/components/schemas/")
                or ref in refs
            ):
                raise XmlCodecError(
                    "XML references must be local, acyclic, and have no siblings."
                )
            try:
                resolved = resolve_local(spec, value)
            except FormMediaError as exc:
                raise XmlCodecError("XML reference could not be resolved.") from exc
            ref_name = ref.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
            return compile_schema(resolved, ref_name, depth + 1, refs | {ref})
        if any(
            key in value
            for key in (
                "allOf",
                "anyOf",
                "oneOf",
                "not",
                "if",
                "then",
                "else",
                "prefixItems",
                "patternProperties",
                "dependentSchemas",
                "$dynamicRef",
            )
        ):
            raise XmlCodecError("Composed or dynamic XML layouts are unsupported.")
        # In OpenAPI 3.0 this keyword admits null independently of the type.
        # The XML encoder cannot represent null; later versions treat it as an
        # annotation and express null through the JSON Schema type instead.
        if not modern and value.get("nullable", False) is not False:
            raise XmlCodecError("Nullable XML values are unsupported.")
        kind = value.get("type")
        if modern and isinstance(kind, list) and len(kind) == 1:
            kind = kind[0]
        if not isinstance(kind, str) or kind not in _KINDS:
            raise XmlCodecError("XML schemas require a supported explicit type.")
        xml = value.get("xml", {})
        if not isinstance(xml, dict) or any(
            not isinstance(key, str)
            or (
                key
                not in {
                    "nodeType",
                    "name",
                    "namespace",
                    "prefix",
                    "attribute",
                    "wrapped",
                }
                and not key.startswith("x-")
            )
            for key in xml
        ):
            raise XmlCodecError("Invalid XML metadata.")
        if "nodeType" in xml and ("attribute" in xml or "wrapped" in xml):
            raise XmlCodecError("XML nodeType cannot be combined with legacy flags.")
        for key in ("attribute", "wrapped"):
            if key in xml and not isinstance(xml[key], bool):
                raise XmlCodecError("XML flags must be boolean.")
        node = xml.get(
            "nodeType",
            "attribute"
            if xml.get("attribute")
            else "element"
            if xml.get("wrapped")
            else "none"
            if kind == "array"
            else "element",
        )
        if (
            not isinstance(node, str)
            or node not in {"element", "attribute", "text", "cdata", "none"}
            or (kind == "array" and node not in {"none", "element"})
            or (kind != "array" and node == "none")
        ):
            raise XmlCodecError("Unsupported XML node type.")
        if (
            (xml.get("attribute") and kind in {"array", "object"})
            or (xml.get("wrapped") and kind != "array")
            or (node in {"attribute", "text", "cdata"} and kind in {"array", "object"})
        ):
            raise XmlCodecError("Unsupported XML value for node type.")
        name = xml.get("name", inferred) if node in {"element", "attribute"} else None
        if node in {"element", "attribute"} and (
            not isinstance(name, str)
            or (
                len(name) > _MAX_NAME
                or not _NAME.fullmatch(name)
                or name.lower() == "xmlns"
            )
        ):
            raise XmlCodecError(
                "XML element and attribute names must be explicit valid names."
            )
        namespace = xml.get("namespace")
        prefix = xml.get("prefix")
        if namespace is not None and (
            not isinstance(namespace, str)
            or len(namespace) > _MAX_NAMESPACE
            or not _IRI.fullmatch(namespace)
            or namespace
            in {"http://www.w3.org/XML/1998/namespace", "http://www.w3.org/2000/xmlns/"}
        ):
            raise XmlCodecError("XML namespace must be a non-relative IRI.")
        if prefix is not None and (
            not isinstance(prefix, str)
            or (len(prefix) > _MAX_NAME or not _NAME.fullmatch(prefix))
            or prefix.lower() in {"xml", "xmlns"}
            or namespace is None
        ):
            raise XmlCodecError("XML prefix requires a namespace and a valid name.")
        if node == "attribute" and namespace is not None and prefix is None:
            raise XmlCodecError("Namespaced XML attributes require an explicit prefix.")
        if node in {"none", "text", "cdata"} and (
            namespace is not None or prefix is not None
        ):
            raise XmlCodecError("Unnamed XML nodes cannot have a namespace.")
        result: dict[str, Any] = {
            "kind": kind,
            "node": node,
            "name": name,
            "namespace": namespace,
            "prefix": prefix,
        }
        if kind == "array":
            result["items"] = compile_schema(
                value.get("items"),
                name if node == "element" else inferred,
                depth + 1,
                refs,
            )
            if result["items"]["node"] != "element":
                raise XmlCodecError("XML array items must be elements.")
        if kind == "object":
            properties = value.get("properties", {})
            if not isinstance(properties, dict) or value.get(
                "additionalProperties"
            ) not in (None, False):
                raise XmlCodecError("Dynamic XML object properties are unsupported.")
            fields = {
                key: compile_schema(child, key, depth + 1, refs)
                for key, child in properties.items()
                if isinstance(key, str)
            }
            if len(fields) != len(properties):
                raise XmlCodecError("Invalid XML property name.")
            validate_xml_fields(fields, prefix, namespace)
            result["properties"] = fields
        return result

    result = compile_schema(schema, None, 0, frozenset())
    if result["node"] != "element":
        raise XmlCodecError("The XML document root must be an element.")
    return result
