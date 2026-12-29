"""Shared extraction of operation security metadata."""

from typing import Any

from openapi_to_mcp.common import MappingError
from openapi_to_mcp.common.form_media import FormMediaError, resolve_local


def operation_security(
    spec: dict[str, Any], operation: dict[str, Any]
) -> list[dict[str, Any]] | None:
    """Return normalized operation or document security requirements."""
    value = (
        operation.get("security") if "security" in operation else spec.get("security")
    )
    if not isinstance(value, list):
        return None
    return [item for item in value if isinstance(item, dict)]


def operation_security_schemes(
    spec: dict[str, Any], requirements: list[dict[str, Any]] | None
) -> dict[str, dict[str, Any]]:
    """Return component definitions referenced by the requirements."""
    if not requirements:
        return {}
    components = spec.get("components", {})
    if not isinstance(components, dict):
        return {}
    schemes = components.get("securitySchemes", {})
    if not isinstance(schemes, dict):
        return {}
    names = {
        name
        for requirement in requirements
        for name in requirement
        if isinstance(name, str)
    }
    resolved = {}
    for name in names:
        scheme = schemes.get(name)
        if not isinstance(scheme, dict):
            continue
        resolved[name] = resolve_security_scheme(spec, scheme)
    return resolved


def resolve_security_scheme(
    spec: dict[str, Any], scheme: dict[str, Any]
) -> dict[str, Any]:
    """Resolve a security scheme without changing its requirement name."""
    if "$ref" in scheme:
        try:
            scheme = resolve_local(spec, scheme)
        except FormMediaError as exc:
            raise MappingError("Unresolvable security scheme reference.") from exc
        kind = scheme.get("type")
        if not isinstance(kind, str) or kind.lower() not in {
            "apikey",
            "http",
            "oauth2",
            "openidconnect",
            "mutualtls",
        }:
            raise MappingError(
                "Security scheme reference does not resolve to a security scheme."
            )
    return scheme
