"""Handler for object schemas."""

from typing import Any

from openapi_to_mcp.schema.handlers.base import SchemaHandler, schema_has_type


class ObjectSchemaHandler(SchemaHandler):
    """Convert object keywords without changing their applicability to other types."""

    def can_handle(self, schema: dict[str, Any]) -> bool:
        """Handle object keywords even if no type is specified."""
        return schema_has_type(schema, "object") or bool(
            schema.keys()
            & {
                "properties",
                "required",
                "additionalProperties",
                "patternProperties",
                "minProperties",
                "maxProperties",
                "dependentRequired",
                "dependentSchemas",
                "propertyNames",
                "unevaluatedProperties",
            }
        )

    def handle(
        self, openapi_schema: dict[str, Any], json_schema: dict[str, Any]
    ) -> None:
        """Convert nested schemas and retain object validation constraints."""
        legacy_object = not self.converter.is_modern_openapi and (
            schema_has_type(openapi_schema, "object") or "properties" in openapi_schema
        )
        if legacy_object and "type" not in json_schema:
            json_schema["type"] = "object"

        self._convert_properties(
            openapi_schema, json_schema, legacy_object=legacy_object
        )
        self._convert_constraints(openapi_schema, json_schema)

    def _convert_properties(
        self,
        openapi_schema: dict[str, Any],
        json_schema: dict[str, Any],
        *,
        legacy_object: bool,
    ) -> None:
        properties = openapi_schema.get("properties")
        if isinstance(properties, dict):
            json_schema["properties"] = {
                name: self.converter.convert(value)
                for name, value in properties.items()
            }
        elif legacy_object:
            json_schema["properties"] = {}

        required = openapi_schema.get("required")
        if isinstance(required, list):
            if self._uses_30_direction():
                annotation = (
                    "readOnly" if self.converter.direction == "request" else "writeOnly"
                )
                converted = json_schema.get("properties", {})
                required = [
                    name
                    for name in required
                    if not isinstance(converted.get(name), dict)
                    or converted[name].get(annotation) is not True
                ]
            json_schema["required"] = required
        elif legacy_object:
            json_schema["required"] = []

    def _convert_constraints(
        self, openapi_schema: dict[str, Any], json_schema: dict[str, Any]
    ) -> None:
        for key in ("additionalProperties", "propertyNames", "unevaluatedProperties"):
            value = openapi_schema.get(key)
            if isinstance(value, bool):
                json_schema[key] = value
            elif isinstance(value, dict):
                json_schema[key] = self.converter.convert(value)
        for key in ("patternProperties", "dependentSchemas"):
            value = openapi_schema.get(key)
            if isinstance(value, dict):
                json_schema[key] = {
                    name: self.converter.convert(child) for name, child in value.items()
                }
        for key in ("minProperties", "maxProperties", "dependentRequired"):
            if key in openapi_schema:
                json_schema[key] = openapi_schema[key]

    def _uses_30_direction(self) -> bool:
        version = self.converter.full_spec.get("openapi", "")
        return isinstance(version, str) and version.startswith("3.0.")
