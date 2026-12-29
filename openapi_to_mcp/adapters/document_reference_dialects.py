"""Validate effective dialects in selected external document fragments."""

from __future__ import annotations

from openapi_to_mcp.adapters.document_reference_context import (
    children,
    is_openapi_document,
)
from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.schema.dialects import SUPPORTED_DIALECTS

_MODERN_DEFAULT = "https://json-schema.org/draft/2020-12/schema"
_LEGACY = "openapi-3.0-schema"
_MAX_NODES = 100_000


def _modern(spec: dict) -> bool:
    version = spec.get("openapi")
    return isinstance(version, str) and version.startswith(("3.1.", "3.2."))


def document_default(document: object, source_spec: dict) -> object:
    """Return the effective default dialect for schemas in a document."""
    if is_openapi_document(document):
        if not _modern(document):
            return _LEGACY
        return document.get("jsonSchemaDialect", _MODERN_DEFAULT)
    return _MODERN_DEFAULT if _modern(source_spec) else _LEGACY


def check_selected_dialects(  # noqa: PLR0913, PLR0917
    document: object,
    node: object,
    role: str,
    inherited: object,
    source_spec: dict,
    work: list[int],
) -> None:
    """Check schema dialects reached through a selected OpenAPI fragment."""
    source_modern = _modern(source_spec)
    other_openapi = is_openapi_document(document)
    legacy_mismatch = other_openapi and _modern(document) != source_modern
    pending = [(node, role, inherited)]
    seen: set[tuple[int, str, int]] = set()
    while pending:
        value, current_role, dialect = pending.pop()
        if isinstance(value, bool) and current_role == "schema":
            work[0] += 1
            if work[0] > _MAX_NODES:
                raise SpecLoaderError(
                    "Reference dialect traversal exceeds the node limit."
                )
            _check_dialect(dialect, source_modern, legacy_mismatch)
            continue
        if not isinstance(value, (dict, list)):
            continue
        marker = (id(value), current_role, id(dialect))
        if marker in seen:
            continue
        seen.add(marker)
        work[0] += 1
        if work[0] > _MAX_NODES:
            raise SpecLoaderError("Reference dialect traversal exceeds the node limit.")
        if isinstance(value, list):
            child_role = "object" if current_role == "map" else current_role
            pending.extend((child, child_role, dialect) for child in value)
            continue
        if current_role == "schema":
            dialect = value.get("$schema", dialect)
            _check_dialect(dialect, source_modern, legacy_mismatch)
        pending.extend(
            (child, child_role, dialect)
            for child, child_role in children(value, current_role)
        )


def _check_dialect(dialect: object, source_modern: bool, mismatch: bool) -> None:  # noqa: FBT001
    if mismatch:
        raise SpecLoaderError(
            "Incompatible OpenAPI 3.0 or earlier and 3.1+ schema dialects across documents."
        )
    if source_modern:
        if not isinstance(dialect, str) or dialect not in SUPPORTED_DIALECTS:
            raise SpecLoaderError(f"Unsupported inherited schema dialect: {dialect!r}")
    elif dialect != _LEGACY:
        raise SpecLoaderError("Incompatible schema dialect for OpenAPI 3.0.")
