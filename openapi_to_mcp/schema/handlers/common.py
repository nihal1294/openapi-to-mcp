"""Common functions for handling schema properties shared across schema types."""

import logging
from typing import Any

from openapi_to_mcp.schema.handlers.base import SchemaHandler

logger = logging.getLogger(__name__)


class CommonSchemaHandler(SchemaHandler):
    """Handler for common schema properties shared across schema types."""

    def can_handle(self, schema: dict[str, Any]) -> bool:
        """This handler can process any schema."""
        return isinstance(schema, dict)

    def handle(
        self, openapi_schema: dict[str, Any], json_schema: dict[str, Any]
    ) -> None:
        """Copies common keywords from OpenAPI schema to JSON schema."""
        self._copy_common_keywords(openapi_schema, json_schema)
        if self.converter.is_modern_openapi and "type" not in openapi_schema:
            # Assertions apply only to matching instance types. In particular,
            # propertyNames often supplies a pattern without an explicit type.
            for key in (
                "pattern",
                "minLength",
                "maxLength",
                "minimum",
                "maximum",
                "exclusiveMinimum",
                "exclusiveMaximum",
                "multipleOf",
            ):
                if key in openapi_schema:
                    json_schema[key] = openapi_schema[key]
        self._handle_nullable(openapi_schema, json_schema)

    def _copy_common_keywords(
        self, openapi_schema: dict[str, Any], json_schema: dict[str, Any]
    ) -> None:
        """Copies common keywords from OpenAPI schema to JSON schema."""
        for key in [
            "description",
            "title",
            "default",
            "const",
            "enum",
            "example",
            "readOnly",
            "writeOnly",
            "deprecated",
            "format",
            "discriminator",
        ]:
            if key in openapi_schema:
                if key == "example":
                    # JSON Schema uses 'examples' array
                    json_schema["examples"] = [openapi_schema[key]]
                else:
                    json_schema[key] = openapi_schema[key]

    def _handle_nullable(
        self, openapi_schema: dict[str, Any], json_schema: dict[str, Any]
    ) -> None:
        """Handles the OpenAPI 'nullable' keyword."""
        # OpenAPI 3.1+ expresses nullability through JSON Schema types.
        version = self.converter.full_spec.get("openapi")
        if isinstance(version, str) and version.startswith(("3.1.", "3.2.")):
            return
        if openapi_schema.get("nullable", False) and "type" in json_schema:
            current_type = json_schema["type"]
            if isinstance(current_type, list):
                if "null" not in current_type:
                    json_schema["type"] = [*current_type, "null"]
            elif current_type != "null":
                json_schema["type"] = [current_type, "null"]
