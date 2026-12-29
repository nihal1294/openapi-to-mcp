"""Bundle opt-in local references into one OpenAPI document."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

import yaml

from openapi_to_mcp.adapters.document_reference_anchors import (
    anchor_index,
    anchor_pointer,
)
from openapi_to_mcp.adapters.document_reference_context import children
from openapi_to_mcp.adapters.document_reference_io import (
    MAX_DOCUMENT_BYTES,
    MAX_DOCUMENTS,
    MAX_REFERENCE_DEPTH,
    MAX_TOTAL_BYTES,
    ensure_pointer,
    read_document,
    reference_target,
    validate_self_identity,
)
from openapi_to_mcp.common.exceptions import SpecLoaderError

_MAX_NESTING = 256
_MAX_NODES = 100_000
_BUNDLE_KEY = "x-openapi-mcp-reference-documents"
_IDENTITY_KEYS = {
    "$id",
    "$dynamicAnchor",
    "$dynamicRef",
    "$recursiveRef",
    "$recursiveAnchor",
}


class DocumentBundler:
    """Rewrite local multi-document references into a single document."""

    def __init__(self, source: str, root: str) -> None:
        root_path = Path(os.path.abspath(root))  # noqa: PTH100
        self.root = root_path.resolve(strict=True)
        if not self.root.is_dir() or source.startswith(("http://", "https://")):
            raise SpecLoaderError(
                "Reference root requires a local source and directory."
            )
        source_path = Path(os.path.abspath(source))  # noqa: PTH100
        self.source = (
            self.root / source_path.relative_to(root_path)
            if source_path.is_relative_to(root_path)
            else source_path
        )
        if not self.source.is_relative_to(self.root):
            raise SpecLoaderError("OpenAPI source must be inside the reference root.")
        self.documents: dict[Path, Any] = {}
        self.digests: dict[str, str] = {}
        self.total_bytes = 0
        self.active: set[Path] = set()
        self.seen: dict[Path, dict[int, set[str]]] = {}
        self.rewritten: set[tuple[Path, int]] = set()
        self.visited_nodes = 0
        self.anchors: dict[Path, dict[str, list[str]]] = {}

    def bundle(self, spec: dict[str, Any], *, source_size: int = 0) -> dict[str, Any]:
        """Return the transformed spec, preserving top-level metadata."""
        if source_size > MAX_DOCUMENT_BYTES:
            raise SpecLoaderError("OpenAPI document exceeds the size limit.")
        self.total_bytes = source_size
        validate_self_identity(spec, self.source, self.root)
        if _BUNDLE_KEY in spec:
            raise SpecLoaderError(f"Reserved extension already present: {_BUNDLE_KEY}")
        self.documents[self.source] = spec
        self._visit_document(self.source, 0)
        external = {
            self._key(path): doc
            for path, doc in self.documents.items()
            if path != self.source
        }
        if external:
            spec[_BUNDLE_KEY] = external
        return spec

    def _key(self, path: Path) -> str:
        return hashlib.sha256(str(path.relative_to(self.root)).encode()).hexdigest()

    def _visit_document(self, path: Path, depth: int) -> None:
        if depth > MAX_REFERENCE_DEPTH:
            raise SpecLoaderError("Reference depth limit exceeded.")
        if path in self.active:
            raise SpecLoaderError(
                "Cyclic references between documents are unsupported."
            )
        self.active.add(path)
        try:
            self.seen.setdefault(path, {})
            self._walk(self.documents[path], path, depth, set(), 0, role="object")
        finally:
            self.active.remove(path)

    def _load(self, path: Path) -> None:
        if path in self.active:
            raise SpecLoaderError(
                "Cyclic references between documents are unsupported."
            )
        if path in self.documents:
            return
        if len(self.documents) >= MAX_DOCUMENTS:
            raise SpecLoaderError("Reference document count limit exceeded.")
        text, size = read_document(self.root, path)
        self.total_bytes += size
        if self.total_bytes > MAX_TOTAL_BYTES:
            raise SpecLoaderError("Reference documents exceed the total size limit.")
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise SpecLoaderError(f"Invalid reference document: {path.name}") from exc
        if not isinstance(document, (dict, list, bool)):
            raise SpecLoaderError(f"Invalid reference document: {path.name}")
        if isinstance(document, dict) and "openapi" in document:
            validate_self_identity(document, path, self.root)
        self.documents[path] = document
        self.digests[self._key(path)] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.seen[path] = {}

    def _visit_target(self, path: Path, node: object, depth: int, role: str) -> None:
        if depth > MAX_REFERENCE_DEPTH:
            raise SpecLoaderError("Reference depth limit exceeded.")
        if path in self.active:
            raise SpecLoaderError(
                "Cyclic references between documents are unsupported."
            )
        self.active.add(path)
        try:
            self._walk(node, path, depth, set(), 0, role=role)
        finally:
            self.active.remove(path)

    def _walk(  # noqa: C901, PLR0913
        self,
        node: object,
        path: Path,
        depth: int,
        ancestors: set[int],
        nesting: int,
        *,
        role: str,
    ) -> None:
        if not isinstance(node, (dict, list)):
            return
        if nesting > _MAX_NESTING or id(node) in ancestors:
            raise SpecLoaderError("Cyclic or excessively nested YAML document.")
        roles = self.seen[path].setdefault(id(node), set())
        if role in roles:
            return
        if (
            roles
            and ({role, *roles} & {"link", "link_map"})
            and ({role, *roles} & {"object", "map", "schema", "schema_map"})
        ):
            raise SpecLoaderError(
                "Reference target appears in incompatible link and schema contexts."
            )
        roles.add(role)
        self.visited_nodes += 1
        if self.visited_nodes > _MAX_NODES:
            raise SpecLoaderError("Reference traversal exceeds the node limit.")
        ancestors = ancestors | {id(node)}
        if isinstance(node, list):
            child_role = "object" if role == "map" else role
            for item in node:
                self._walk(item, path, depth, ancestors, nesting + 1, role=child_role)
            return
        is_map = role in {"map", "schema_map", "link_map", "callback_map", "paths_map"}
        unsupported = _IDENTITY_KEYS.intersection(node) if not is_map else set()
        if unsupported:
            keyword = min(unsupported)
            raise SpecLoaderError(
                f"Unsupported {keyword}: reference bundling cannot preserve schema identity or dynamic reference semantics."
            )
        identity = (path, id(node))
        if not is_map and "$ref" in node and identity not in self.rewritten:
            self.rewritten.add(identity)
            self._rewrite(node, path, depth, role)
        for value, child_role in children(node, role):
            self._walk(value, path, depth, ancestors, nesting + 1, role=child_role)

    def _rewrite(self, node: dict[str, Any], path: Path, depth: int, role: str) -> None:
        ref = node["$ref"]
        if not isinstance(ref, str):
            raise SpecLoaderError("Reference must be a string.")
        target, fragment = reference_target(ref, path, self.root)
        if target != path:
            if depth + 1 > MAX_REFERENCE_DEPTH:
                raise SpecLoaderError("Reference depth limit exceeded.")
            if target in self.active:
                raise SpecLoaderError(
                    "Cyclic references between documents are unsupported."
                )
            self._load(target)
        if fragment and not fragment.startswith("/"):
            if target not in self.anchors:
                self.anchors[target] = anchor_index(self.documents[target])
            fragment = anchor_pointer(self.anchors[target], fragment)
        target_node = ensure_pointer(self.documents[target], fragment, ref)
        prefix = "" if target == self.source else f"/{_BUNDLE_KEY}/{self._key(target)}"
        node["$ref"] = "#" + quote(prefix + fragment, safe="/~")
        if target == path:
            self._walk(target_node, path, depth, set(), 0, role=role)
        else:
            self._visit_target(target, target_node, depth + 1, role)
