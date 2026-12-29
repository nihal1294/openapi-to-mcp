"""Bounded, local-only document reads for reference bundling."""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from openapi_to_mcp.common.exceptions import SpecLoaderError

MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_DOCUMENTS = 32
MAX_REFERENCE_DEPTH = 16
MAX_POINTER_DEPTH = 256


def reference_target(ref: str, current: Path, root: Path) -> tuple[Path, str]:
    """Resolve a relative document reference without allowing remote identities."""
    parts = urlsplit(ref)
    if parts.scheme or parts.netloc or parts.query or "\\" in ref:
        raise SpecLoaderError(f"Unsupported reference identity: {ref}")
    path = unquote(parts.path, errors="strict")
    fragment = unquote(parts.fragment, errors="strict")
    if path.startswith("/") or "\\" in path or "\x00" in path:
        raise SpecLoaderError(f"Unsupported reference identity: {ref}")
    if (
        fragment
        and not fragment.startswith("/")
        and not re.fullmatch(r"[A-Za-z_][-A-Za-z0-9._]*", fragment)
    ):
        raise SpecLoaderError(f"Unsupported reference fragment: {ref}")
    if fragment.startswith("/") and any(
        token.replace("~0", "").replace("~1", "").find("~") >= 0
        for token in fragment.split("/")
    ):
        raise SpecLoaderError(f"Invalid JSON Pointer in reference: {ref}")
    target = Path(os.path.abspath(current.parent / path)) if path else current  # noqa: PTH100
    if not target.is_relative_to(root):
        raise SpecLoaderError(f"Reference escapes the configured root: {ref}")
    if path and target.suffix.lower() not in {".json", ".yaml", ".yml"}:
        raise SpecLoaderError(f"Unsupported reference document type: {ref}")
    return target, fragment


def read_document(root: Path, path: Path) -> tuple[str, int]:
    """Read a document below root without following symlink components."""
    parts = path.relative_to(root).parts
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise SpecLoaderError(
            "Safe local reference loading is unsupported on this platform."
        )
    flags = os.O_RDONLY | os.O_NOFOLLOW
    opened: list[int] = []
    try:
        directory = os.open(root, flags | os.O_DIRECTORY)
        opened.append(directory)
        for part in parts[:-1]:
            directory = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            opened.append(directory)
        fd = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=directory)
        opened.append(fd)
        import stat  # noqa: PLC0415

        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SpecLoaderError("Reference target must be a regular file.")
        with os.fdopen(os.dup(fd), "rb") as stream:
            data = stream.read(MAX_DOCUMENT_BYTES + 1)
        if len(data) > MAX_DOCUMENT_BYTES:
            raise SpecLoaderError("Reference document exceeds the size limit.")
        return data.decode("utf-8"), len(data)
    except (OSError, UnicodeError, IndexError) as exc:
        raise SpecLoaderError(
            f"Cannot safely read reference document: {path.name}"
        ) from exc
    finally:
        for fd in reversed(opened):
            os.close(fd)


def ensure_pointer(document: object, fragment: str, ref: str) -> object:
    """Verify a JSON Pointer exists in the referenced document."""
    current = document
    if not fragment:
        return current
    tokens = fragment[1:].split("/")
    if len(tokens) > MAX_POINTER_DEPTH:
        raise SpecLoaderError("Reference pointer exceeds the depth limit.")
    for encoded_token in tokens:
        token = encoded_token.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(current, dict):
                current = current[token]
            elif isinstance(current, list) and token.isascii() and token.isdigit():
                if len(token) > 1 and token.startswith("0"):
                    raise KeyError(token)  # noqa: TRY301
                current = current[int(token)]
            else:
                raise KeyError(token)  # noqa: TRY301
        except (KeyError, IndexError, ValueError) as exc:
            raise SpecLoaderError(f"Reference pointer does not exist: {ref}") from exc
    return current


def validate_self_identity(spec: dict, path: Path, root: Path) -> None:
    """Accept only an OpenAPI self URI that identifies the same local file."""
    if "$self" not in spec:
        return
    identity = spec["$self"]
    if not isinstance(identity, str) or "#" in identity:
        raise SpecLoaderError(
            "Unsupported OpenAPI $self identity; expected a local self-reference."
        )
    target, fragment = reference_target(identity, path, root)
    if not identity or fragment or target != path:
        raise SpecLoaderError(
            "Unsupported OpenAPI $self identity; expected the source file itself."
        )


def resolve_source_root(source: str, root: str) -> tuple[Path, Path]:
    """Resolve the chosen root without following selected-source symlinks."""
    root_path = Path(os.path.abspath(root))  # noqa: PTH100
    resolved_root = root_path.resolve(strict=True)
    if not resolved_root.is_dir() or source.startswith(("http://", "https://")):
        raise SpecLoaderError("Reference root requires a local source and directory.")
    source_path = Path(os.path.abspath(source))  # noqa: PTH100
    selected = (
        resolved_root / source_path.relative_to(root_path)
        if source_path.is_relative_to(root_path)
        else source_path
    )
    if not selected.is_relative_to(resolved_root):
        raise SpecLoaderError("OpenAPI source must be inside the reference root.")
    return resolved_root, selected
