from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

import requests
import yaml

from openapi_to_mcp.adapters.document_reference_bundle import DocumentBundler
from openapi_to_mcp.adapters.document_reference_io import (
    MAX_DOCUMENT_BYTES,
    read_document,
)
from openapi_to_mcp.adapters.document_reference_local_anchors import (
    normalize_local_schema_anchors,
)
from openapi_to_mcp.adapters.document_reference_validation import validate_spec
from openapi_to_mcp.common.exceptions import SpecLoaderError

logger = logging.getLogger(__name__)


class SpecLoader:
    """Handles loading and validation of OpenAPI specifications from files or URLs."""

    def __init__(self, source: str) -> None:
        """
        Initialize the spec loader with a source.

        Args:
            source: Path or URL to the OpenAPI specification
        """
        self.source = source
        self.spec = None
        self._content = None
        self._validated = False
        self._reference_digests: dict[str, str] = {}
        self._reference_root: str | None = None

    def load_and_validate(self) -> dict:
        """
        Load the OpenAPI spec from the source and validate it.

        Returns:
            The loaded and validated specification dictionary.

        Raises:
            SpecLoaderError: If loading or validation fails.
        """
        logger.info("Loading OpenAPI spec from: %s", self.source)
        self._validated = False
        self._reference_digests = {}
        self._reference_root = os.environ.get("OPENAPI_MCP_REFERENCE_ROOT")
        reference_root = self._reference_root
        if reference_root is not None and (
            not reference_root or self.source.startswith(("http://", "https://"))
        ):
            raise SpecLoaderError(
                "Reference root requires a local source and nonempty directory."
            )
        self._load_content()
        self._parse_and_validate()
        self._validated = True
        logger.info("OpenAPI spec loaded and validated successfully.")
        return self.spec

    def loaded_text_sha256(self) -> str:
        """Hash the decoded text used in the last successful validation."""
        if not self._validated or self._content is None:
            raise SpecLoaderError(
                "Internal error: no validated spec content available."
            )
        return hashlib.sha256(self._content.encode("utf-8")).hexdigest()

    def reference_content_sha256(self) -> dict[str, str]:
        """Return hashed relative identifiers and content hashes after successful loading."""
        if not self._validated:
            raise SpecLoaderError(
                "Internal error: no validated reference content available."
            )
        return dict(self._reference_digests)

    def _load_content(self) -> None:
        """
        Load the raw content from file or URL.

        Raises:
            SpecLoaderError: If loading fails.
        """
        if self.source.startswith(("http://", "https://")):
            self._load_from_url()
        else:
            self._load_from_file()

    def _load_from_url(self) -> None:
        """
        Load content from a URL.

        Raises:
            SpecLoaderError: If the URL request fails.
        """
        try:
            logger.debug("Fetching spec from URL: %s", self.source)
            response = requests.get(self.source, timeout=10)
            response.raise_for_status()
            self._content = response.text
            logger.debug("Successfully fetched spec from URL.")
        except requests.exceptions.Timeout as e:
            logger.exception(
                "Timeout occurred while fetching spec from URL: %s", self.source
            )
            err_msg = f"Timeout fetching OpenAPI spec from URL '{self.source}'"
            raise SpecLoaderError(err_msg) from e
        except requests.exceptions.RequestException as e:
            logger.exception("Error fetching spec from URL '%s'", self.source)
            err_msg = f"Error fetching OpenAPI spec from URL '{self.source}': {e}"
            raise SpecLoaderError(err_msg) from e

    def _load_from_file(self) -> None:
        """
        Load content from a file.

        Raises:
            SpecLoaderError: If the file cannot be read.
        """
        try:
            reference_root = self._reference_root
            if reference_root is not None:
                bundler = DocumentBundler(self.source, reference_root)
                self._content, _ = read_document(bundler.root, bundler.source)
                return
            source_path = Path(self.source)
            logger.debug("Reading spec from file: %s", source_path)
            if not source_path.is_file():
                raise FileNotFoundError(f"File not found: {source_path}")  # noqa: TRY301
            with source_path.open("r", encoding="utf-8") as f:
                self._content = f.read()
            logger.debug("Successfully read spec from file.")
        except SpecLoaderError:
            raise
        except FileNotFoundError as e:
            logger.exception("OpenAPI spec file not found at '%s'", self.source)
            err_msg = f"OpenAPI spec file not found at '{self.source}'"
            raise SpecLoaderError(err_msg) from e
        except Exception as e:
            logger.exception("Error reading OpenAPI spec file '%s'", self.source)
            err_msg = f"Error reading OpenAPI spec file '{self.source}': {e}"
            raise SpecLoaderError(err_msg) from e

    def _parse_and_validate(self) -> None:
        """
        Parse the loaded content and validate the spec.

        Raises:
            SpecLoaderError: If parsing or validation fails.
        """
        if self._content is None:
            logger.error("Internal error: Spec content not loaded before parsing.")
            err_msg = "Internal error: Spec content not loaded before parsing."
            raise SpecLoaderError(err_msg)

        try:
            if (
                self._reference_root is not None
                and len(self._content.encode("utf-8")) > MAX_DOCUMENT_BYTES
            ):
                raise SpecLoaderError("OpenAPI document exceeds the size limit.")  # noqa: TRY301
            logger.debug("Parsing spec content (YAML/JSON).")
            self.spec = yaml.safe_load(self._content)
            if not isinstance(self.spec, dict):
                err_msg = "Parsed specification is not a valid dictionary structure."
                exception = SpecLoaderError(err_msg)
                logger.error(err_msg, exc_info=exception)
                raise exception  # noqa: TRY301

            reference_root = self._reference_root
            if reference_root is not None:
                bundler = DocumentBundler(self.source, reference_root)
                self.spec = bundler.bundle(
                    self.spec, source_size=len(self._content.encode("utf-8"))
                )
                self._reference_digests = bundler.digests
            else:
                normalize_local_schema_anchors(self.spec)

            logger.debug("Validating OpenAPI spec structure.")
            validate_spec(self.spec)
            logger.debug("OpenAPI spec structure validation successful.")

        except yaml.YAMLError as e:
            logger.exception("Error parsing OpenAPI spec content (YAML/JSON)")
            err_msg = f"Error parsing OpenAPI spec content (YAML/JSON): {e}"
            raise SpecLoaderError(err_msg) from e
        except Exception as e:
            logger.exception("OpenAPI spec validation failed")
            err_msg = f"OpenAPI spec validation failed: {e}"
            raise SpecLoaderError(err_msg) from e
