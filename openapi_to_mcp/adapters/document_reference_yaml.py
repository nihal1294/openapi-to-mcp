"""Bound YAML merge processing and detach shared mutable aliases."""

from __future__ import annotations

from typing import Any

import yaml

from openapi_to_mcp.common.exceptions import SpecLoaderError

_MAX_NODES = 100_000
_MAX_DEPTH = 256


class _BoundedSafeLoader(yaml.SafeLoader):
    def __init__(self, stream: str) -> None:
        super().__init__(stream)
        self._merge_active: set[int] = set()
        self._merge_work = 0
        self.has_mutable_aliases = False

    def compose_node(self, parent: Any, index: Any) -> yaml.nodes.Node:  # noqa: ANN401
        """Identify aliases of collections before the parser constructs them."""
        if self.check_event(yaml.events.AliasEvent):
            event = self.peek_event()
            target = self.anchors.get(event.anchor)
            if isinstance(target, (yaml.nodes.MappingNode, yaml.nodes.SequenceNode)):
                self.has_mutable_aliases = True
        return super().compose_node(parent, index)

    def flatten_mapping(self, node: yaml.nodes.MappingNode) -> None:
        """Bound PyYAML's eager merge expansion and reject merge cycles."""
        has_merge = any(key.tag == "tag:yaml.org,2002:merge" for key, _ in node.value)
        if not has_merge and not self._merge_active:
            super().flatten_mapping(node)
            return
        if id(node) in self._merge_active:
            raise SpecLoaderError("Cyclic YAML merge aliases are unsupported.")
        if len(self._merge_active) >= _MAX_DEPTH:
            raise SpecLoaderError("YAML merge nesting exceeds the depth limit.")
        self._merge_work += len(node.value) + 1
        if self._merge_work > _MAX_NODES:
            raise SpecLoaderError("YAML merge expansion exceeds the node limit.")
        self._merge_active.add(id(node))
        try:
            super().flatten_mapping(node)
        finally:
            self._merge_active.remove(id(node))


def load_yaml_document(text: str) -> object:
    """Safely parse a YAML or JSON document with bounded merge processing."""
    loader = _BoundedSafeLoader(text)
    try:
        value = loader.get_single_data()
        return detach_aliases(value) if loader.has_mutable_aliases else value
    finally:
        loader.dispose()


def detach_aliases(value: Any) -> Any:  # noqa: ANN401
    """Copy each occurrence of mutable YAML nodes, rejecting cycles and expansion."""
    count = [0]
    seen: set[int] = set()

    def copy(node: Any, active: set[int], depth: int, *, expanded: bool) -> Any:  # noqa: ANN401
        collection = isinstance(node, (dict, list))
        if collection and (depth > _MAX_DEPTH or id(node) in active):
            raise SpecLoaderError("Cyclic or excessively nested YAML aliases.")
        expanded = expanded or (collection and id(node) in seen)
        if expanded:
            count[0] += 1
            if count[0] > _MAX_NODES:
                raise SpecLoaderError("YAML alias expansion exceeds the node limit.")
        if not collection:
            return node
        seen.add(id(node))
        active.add(id(node))
        try:
            if isinstance(node, list):
                return [
                    copy(item, active, depth + 1, expanded=expanded) for item in node
                ]
            return {
                key: copy(item, active, depth + 1, expanded=expanded)
                for key, item in node.items()
            }
        finally:
            active.remove(id(node))

    return copy(value, set(), 0, expanded=False)
