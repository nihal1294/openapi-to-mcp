"""Handler for array schemas."""

import logging
from typing import Any

from openapi_to_mcp.schema.handlers.base import SchemaHandler, schema_has_type

logger = logging.getLogger(__name__)


class ArraySchemaHandler(SchemaHandler):
    """Handler for array schema types."""

    def can_handle(self, schema: dict[str, Any]) -> bool:
        """Check if this handler can process the given schema."""
        # Handle explicit type=array or schemas with 'items'
        return isinstance(schema, dict) and (
            schema_has_type(schema, "array")
            or any(
                key in schema
                for key in (
                    "items",
                    "contains",
                    "minContains",
                    "maxContains",
                    "prefixItems",
                    "unevaluatedItems",
                    "minItems",
                    "maxItems",
                    "uniqueItems",
                )
            )
        )

    def handle(
        self, openapi_schema: dict[str, Any], json_schema: dict[str, Any]
    ) -> None:
        """
        Process array schema and update the JSON schema accordingly.

        Handles items and array constraints.
        """
        if "prefixItems" in openapi_schema:
            json_schema["prefixItems"] = [
                self.converter.convert(item) for item in openapi_schema["prefixItems"]
            ]
        if "unevaluatedItems" in openapi_schema:
            json_schema["unevaluatedItems"] = self.converter.convert(
                openapi_schema["unevaluatedItems"]
            )
        if "items" in openapi_schema:
            json_schema["items"] = self.converter.convert(openapi_schema["items"])
        if "contains" in openapi_schema:
            json_schema["contains"] = self.converter.convert(openapi_schema["contains"])

        for key in [
            "minItems",
            "maxItems",
            "uniqueItems",
            "minContains",
            "maxContains",
        ]:
            if key in openapi_schema:
                json_schema[key] = openapi_schema[key]
