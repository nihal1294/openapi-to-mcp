"""Shared inventory of operations declared by an OpenAPI document."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import unquote

from openapi_to_mcp.common.exceptions import MappingError

if TYPE_CHECKING:
    from collections.abc import Iterator

_FIXED_OPERATION_FIELDS = frozenset(
    {"get", "post", "put", "delete", "patch", "options", "head", "trace"}
)


@dataclass(frozen=True)
class OperationRef:
    """One declared operation together with its source and containing path item."""

    method: str
    path: str
    path_item: dict[str, Any]
    operation: dict[str, Any]
    location: str
    origin: Literal["fixed", "additional"]


@dataclass(frozen=True)
class PathItemError:
    """A Path Item whose operations cannot be determined safely."""

    path: str
    error: MappingError


def iter_operations(spec: dict[str, Any]) -> list[OperationRef]:
    """Return the operation inventory or raise on an invalid Path Item."""
    operations: list[OperationRef] = []
    for item in iter_operation_results(spec):
        if isinstance(item, PathItemError):
            raise item.error
        operations.append(item)
    return operations


def iter_operation_results(
    spec: dict[str, Any],
) -> Iterator[OperationRef | PathItemError]:
    """Yield operations and Path Item failures in source order."""
    paths = spec.get("paths", {})
    if not isinstance(paths, dict):
        return
    supports_openapi_32_operations = _uses_openapi_32_operations(spec)
    for path, path_item in paths.items():
        if not isinstance(path, str) or not isinstance(path_item, dict):
            continue
        try:
            resolved = _resolve_path_item(spec, path_item)
        except MappingError as exc:
            yield PathItemError(path, exc)
            continue
        yield from _path_operations(
            path,
            resolved,
            supports_openapi_32_operations=supports_openapi_32_operations,
        )


def _path_operations(
    path: str, path_item: dict[str, Any], *, supports_openapi_32_operations: bool
) -> list[OperationRef]:
    path_location = f"paths.{path}"
    operations: list[OperationRef] = []
    for field, value in path_item.items():
        if _is_fixed_operation(
            field, supports_openapi_32_operations=supports_openapi_32_operations
        ):
            if isinstance(value, dict):
                operations.append(
                    OperationRef(
                        method=field.upper(),
                        path=path,
                        path_item=path_item,
                        operation=value,
                        location=f"{path_location}.{field}",
                        origin="fixed",
                    )
                )
            continue
        if field == "additionalOperations" and supports_openapi_32_operations:
            operations.extend(_additional_operations(path, path_item, value))
    return operations


def _is_fixed_operation(field: str, *, supports_openapi_32_operations: bool) -> bool:
    return field in _FIXED_OPERATION_FIELDS or (
        supports_openapi_32_operations and field == "query"
    )


def _additional_operations(
    path: str, path_item: dict[str, Any], value: object
) -> list[OperationRef]:
    if not isinstance(value, dict):
        return []
    operations: list[OperationRef] = []
    for method, operation in value.items():
        if not isinstance(method, str) or not isinstance(operation, dict):
            continue
        operations.append(
            OperationRef(
                method=method,
                path=path,
                path_item=path_item,
                operation=operation,
                location=f"paths.{path}.additionalOperations.{method}",
                origin="additional",
            )
        )
    return operations


def _uses_openapi_32_operations(spec: dict[str, Any]) -> bool:
    version = spec.get("openapi")
    return isinstance(version, str) and version.startswith("3.2")


def _resolve_path_item(
    spec: dict[str, Any], path_item: dict[str, Any]
) -> dict[str, Any]:
    """Resolve Path Item refs while rejecting ambiguous overlapping siblings."""
    visited: set[str] = set()
    current = path_item
    layers: list[dict[str, Any]] = []
    while "$ref" in current:
        ref = current["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/") or ref in visited:
            raise MappingError("Unsupported or cyclic Path Item reference.")
        visited.add(ref)
        layers.append({key: value for key, value in current.items() if key != "$ref"})
        current = _local_path_item(spec, ref)
    merged = dict(current)
    for layer in reversed(layers):
        if merged.keys() & layer.keys():
            raise MappingError(
                "Conflicting Path Item reference siblings are unsupported."
            )
        merged.update(layer)
    return merged


def _local_path_item(spec: dict[str, Any], ref: str) -> dict[str, Any]:
    node: Any = spec
    try:
        for part in unquote(ref[2:]).split("/"):
            key = part.replace("~1", "/").replace("~0", "~")
            if isinstance(node, dict):
                node = node[key]
            elif (
                isinstance(node, list)
                and key.isascii()
                and key.isdigit()
                and (key == "0" or not key.startswith("0"))
            ):
                node = node[int(key)]
            else:
                raise KeyError(key)  # noqa: TRY301
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise MappingError("Unresolved Path Item reference.") from exc
    if not isinstance(node, dict):
        raise MappingError("Path Item reference must resolve to an object.")
    return node
