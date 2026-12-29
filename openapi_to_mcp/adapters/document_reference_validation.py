"""Offline OpenAPI document validation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from jsonschema_path import SchemaAccessor, SchemaPath
from openapi_spec_validator.shortcuts import get_validator_cls
from openapi_spec_validator.validation.keywords import OpenAPIV31SchemaValidator
from referencing import Registry
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

from openapi_to_mcp.common.exceptions import SpecLoaderError
from openapi_to_mcp.schema.dialects import OAS_DIALECT_ALIASES

if TYPE_CHECKING:
    from jsonschema.protocols import Validator


def validate_spec(spec: dict) -> None:
    """Validate with only the selected document registered for reference lookup."""
    # The default SchemaPath retriever can open URLs even with an empty handler
    # mapping. Use a registry with no retrieval callback for every URI scheme.
    resolver = Registry().resolver_with_root(DRAFT202012.create_resource(spec))
    document = SchemaPath(SchemaAccessor(spec, resolver))
    try:
        validator = get_validator_cls(spec)(document)
        registry = validator.keyword_validators_registry
        keyword = registry.keyword_validators["schema"]
        if issubclass(keyword, OpenAPIV31SchemaValidator):
            # Use the bundled OAS metaschemas for the corresponding dated
            # dialects without changing the input or global validator registry.
            class LocalDialectValidator(keyword):
                def _get_validator_class_for_dialect(
                    self, dialect_id: str
                ) -> type[Validator] | None:
                    return super()._get_validator_class_for_dialect(
                        OAS_DIALECT_ALIASES.get(dialect_id, dialect_id)
                    )

            registry["schema"] = LocalDialectValidator(registry)
        validator.validate()
    except Unresolvable as exc:
        raise SpecLoaderError(
            "Unable to resolve a local reference. Bundle external references "
            "into the input document before generation."
        ) from exc
