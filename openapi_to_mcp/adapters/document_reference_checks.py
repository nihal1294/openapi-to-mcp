"""Validate and locate a selected local document fragment."""

from openapi_to_mcp.adapters.document_reference_dialects import check_selected_dialects
from openapi_to_mcp.adapters.document_reference_io import ensure_pointer
from openapi_to_mcp.adapters.document_reference_scope import check_fragment_scope


def check_reference(  # noqa: PLR0913
    document: object,
    fragment: str,
    ref: str,
    role: str,
    *,
    source_spec: dict,
    work: list[int],
) -> object:
    """Return a fragment after checking its inherited scope and dialect."""
    inherited = check_fragment_scope(document, fragment, role, source_spec)
    target = ensure_pointer(document, fragment, ref)
    check_selected_dialects(document, target, role, inherited, source_spec, work)
    return target
