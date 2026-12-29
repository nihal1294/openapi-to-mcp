"""Select and safely expand OpenAPI server declarations."""

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from openapi_to_mcp.common.exceptions import MappingError

_VARIABLE = re.compile(r"\{([^{}]+)\}")
_SAFE_DEFAULT = re.compile(r"^[A-Za-z0-9._~-]*$")


def select_server(  # noqa: C901
    spec: dict[str, Any],
    path_item: dict[str, Any],
    operation: dict[str, Any],
    *,
    document_url: str | None = None,
) -> dict[str, str] | None:
    """Return the first effective server; callers must separately opt in to use it."""
    servers: Any = None
    for owner in (operation, path_item, spec):
        if "servers" in owner:
            servers = owner["servers"]
            break
    if not servers:
        return None
    if not isinstance(servers, list) or not isinstance(servers[0], dict):
        raise MappingError("Invalid server declaration")
    server = servers[0]
    template = server.get("url")
    variables = server.get("variables", {})
    if not isinstance(template, str) or not template or not isinstance(variables, dict):
        raise MappingError("Invalid server URL or variables")

    def substitute(match: re.Match[str]) -> str:
        variable = variables.get(match.group(1))
        if not isinstance(variable, dict) or not isinstance(
            variable.get("default"), str
        ):
            raise MappingError("Server variable requires a string default")
        default = variable["default"]
        enum = variable.get("enum")
        if (
            default in (".", "..")
            or not _SAFE_DEFAULT.fullmatch(default)
            or (
                enum is not None and (not isinstance(enum, list) or default not in enum)
            )
        ):
            raise MappingError("Invalid server variable default")
        return default

    url = _VARIABLE.sub(substitute, template)
    if (
        "{" in url
        or "}" in url
        or "\\" in url
        or "?" in url
        or "#" in url
        or bool(re.search(r"[\x00-\x20\x7f]", url))
        or url.startswith("//")
    ):
        raise MappingError("Invalid server URL template")
    parsed = urlsplit(url)
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise MappingError("Server URL cannot contain credentials, query, or fragment")
    if parsed.scheme:
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise MappingError("Server URL must use HTTP or HTTPS")
    elif parsed.netloc:
        raise MappingError("Server URL must not use a network-path reference")
    elif document_url:
        base = urlsplit(document_url)
        if (
            base.scheme not in ("http", "https")
            or not base.hostname
            or base.username
            or base.password
        ):
            raise MappingError("Document URL must be an absolute HTTP(S) URL")
        url = urljoin(document_url, url)
    return {"url": url}
