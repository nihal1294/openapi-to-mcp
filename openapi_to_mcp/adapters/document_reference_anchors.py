"""Index static schema anchors while excluding literal instance data."""

from __future__ import annotations

from openapi_to_mcp.adapters.document_reference_context import DATA_KEYS, MAP_KEYS
from openapi_to_mcp.adapters.document_reference_local_anchors import schema_nodes
from openapi_to_mcp.common.exceptions import SpecLoaderError

_MAX_NODES = 100_000


def anchor_index(document: object) -> dict[str, list[str]]:
    """Find anchors and their JSON Pointer paths without traversing annotations."""
    result: dict[str, list[str]] = {}
    if isinstance(document, dict) and isinstance(document.get("openapi"), str):
        for schema, pointer in schema_nodes(document):
            if "$anchor" in schema:
                anchor = schema["$anchor"]
                if not isinstance(anchor, str):
                    raise SpecLoaderError("Invalid schema anchor.")
                result.setdefault(anchor, []).append(pointer)
        return result
    return _standalone_anchors(document)


def _standalone_anchors(document: object) -> dict[str, list[str]]:
    """Index schema files that do not have an OpenAPI document root."""
    result: dict[str, list[str]] = {}
    pending: list[tuple[object, str, bool]] = [(document, "", False)]
    seen: set[int] = set()
    while pending:
        node, pointer, keyed_map = pending.pop()
        if not isinstance(node, (dict, list)) or id(node) in seen:
            continue
        seen.add(id(node))
        if len(seen) > _MAX_NODES:
            raise SpecLoaderError("Reference anchor index exceeds the node limit.")
        if isinstance(node, list):
            pending.extend(
                (child, f"{pointer}/{index}", False) for index, child in enumerate(node)
            )
            continue
        anchor = node.get("$anchor") if not keyed_map else None
        if anchor is not None:
            if not isinstance(anchor, str):
                raise SpecLoaderError("Invalid schema anchor.")
            result.setdefault(anchor, []).append(pointer)
        for key, child in node.items():
            if not isinstance(key, str):
                continue
            if not keyed_map and (key in DATA_KEYS or key.startswith("x-")):
                continue
            token = key.replace("~", "~0").replace("/", "~1")
            pending.append(
                (child, f"{pointer}/{token}", key in MAP_KEYS and not keyed_map)
            )
    return result


def anchor_pointer(index: dict[str, list[str]], anchor: str) -> str:
    """Return the pointer for one uniquely declared anchor."""
    matches = index.get(anchor, [])
    if len(matches) != 1:
        kind = "Ambiguous" if matches else "Unresolved"
        raise SpecLoaderError(f"{kind} local schema anchor: #{anchor}")
    return matches[0]
