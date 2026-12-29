"""Opt-in extraction of descriptive OpenAPI metadata.

Returned strings are untrusted text; consumers must escape them for their output
context. Extraction never dereferences external URLs.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

_SENSITIVE = re.compile(
    r"(?i)(password|passwd|secret|token|authorization|credential|api[-_]?key|cookie)"
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+\S+")
_INFO_FIELDS = {"title", "summary", "description", "termsOfService", "version"}
_TAG_FIELDS = {"name", "summary", "description", "parent", "kind"}
_DOC_FIELDS = {"description", "url"}
_MAX_DEPTH = 16


def _url(value: str) -> str:
    try:
        parts = urlsplit(value)
        if not parts.scheme and not parts.netloc:
            return urlunsplit(("", "", parts.path, "", ""))
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        if parts.port is not None:
            host = f"{host}:{parts.port}"
        return urlunsplit((parts.scheme, host, parts.path, "", ""))
    except ValueError:
        return "[redacted]"


def _safe(value: Any, *, depth: int = 0) -> Any:  # noqa: ANN401, PLR0911
    if depth > _MAX_DEPTH:
        return "[truncated]"
    if isinstance(value, dict):
        return {
            str(k): "[redacted]"
            if _SENSITIVE.search(str(k))
            else _safe(v, depth=depth + 1)
            for k, v in value.items()
            if isinstance(k, str)
        }
    if isinstance(value, list):
        return [_safe(item, depth=depth + 1) for item in value]
    if isinstance(value, str):
        if _BEARER.search(value):
            return "[redacted]"
        if value.startswith(("http://", "https://")):
            return _url(value)
        return value
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return "[unsupported]"


def _fields(source: object, names: set[str]) -> dict[str, Any]:
    if not isinstance(source, dict):
        return {}
    return {
        name: _url(source[name])
        if name in {"url", "termsOfService", "externalValue"}
        and isinstance(source[name], str)
        else _safe(source[name])
        for name in sorted(names)
        if name in source
    }


def _extensions(source: dict[str, Any], names: frozenset[str]) -> dict[str, Any]:
    return {
        name: _safe(source[name])
        for name in sorted(names)
        if name.startswith("x-") and not _SENSITIVE.search(name) and name in source
    }


def document_metadata(
    spec: dict[str, Any],
    *,
    fields: frozenset[str] = frozenset(),
    extension_names: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Extract selected document fields and explicitly named root extensions."""
    result: dict[str, Any] = {}
    if "info" in fields and isinstance(spec.get("info"), dict):
        info = spec["info"]
        result["info"] = _fields(info, _INFO_FIELDS)
        for key, allowed in (
            ("contact", {"name", "url", "email"}),
            ("license", {"name", "identifier", "url"}),
        ):
            if isinstance(info.get(key), dict):
                result["info"][key] = _fields(info[key], allowed)
    if "externalDocs" in fields and isinstance(spec.get("externalDocs"), dict):
        result["externalDocs"] = _fields(spec["externalDocs"], _DOC_FIELDS)
    if "tags" in fields and isinstance(spec.get("tags"), list):
        result["tags"] = []
        for tag in spec["tags"]:
            if not isinstance(tag, dict):
                continue
            entry = _fields(tag, _TAG_FIELDS)
            if isinstance(tag.get("externalDocs"), dict):
                entry["externalDocs"] = _fields(tag["externalDocs"], _DOC_FIELDS)
            result["tags"].append(entry)
    result.update(_extensions(spec, extension_names))
    return result


def operation_metadata(
    operation: dict[str, Any],
    *,
    fields: frozenset[str] = frozenset(),
    extension_names: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Extract explicitly selected operation annotations without executing them."""
    result = _fields(operation, set(fields) & {"summary", "description", "tags"})
    if "externalDocs" in fields and isinstance(operation.get("externalDocs"), dict):
        result["externalDocs"] = _fields(operation["externalDocs"], _DOC_FIELDS)
    result.update(_extensions(operation, extension_names))
    return result


def example_metadata(
    example: dict[str, Any], *, include_values: bool = False
) -> dict[str, Any]:
    """Describe an Example Object without resolving or fetching its contents."""
    result = _fields(example, {"summary", "description"})
    if isinstance(example.get("$ref"), str):
        ref = example["$ref"]
        result["reference"] = ref if ref.startswith("#/") else "[external reference]"
    kinds = [
        key
        for key in ("value", "dataValue", "serializedValue", "externalValue")
        if key in example
    ]
    if kinds:
        result["valueFields"] = kinds
    if include_values:
        result.update(_fields(example, set(kinds)))
    return result
