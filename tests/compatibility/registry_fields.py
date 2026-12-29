"""Unverified OpenAPI schema, object and appendix field index."""

from tests.compatibility.registry_helpers import OAS, _inventory

MATRIX: list[dict] = []

# Each entry identifies a separately reviewable field or feature. No outcome is
# inferred from a neighboring row or SDK availability.
for field in (
    "type",
    "properties",
    "required",
    "additionalProperties",
    "patternProperties",
    "prefixItems",
    "items",
    "contains",
    "minContains",
    "maxContains",
    "minProperties",
    "maxProperties",
    "dependentRequired",
    "dependentSchemas",
    "unevaluatedProperties",
    "unevaluatedItems",
    "allOf",
    "anyOf",
    "oneOf",
    "not",
    "if",
    "then",
    "else",
    "$id",
    "$ref",
    "$dynamicRef",
    "$dynamicAnchor",
    "$schema",
    "readOnly",
    "writeOnly",
    "format",
    "default",
    "discriminator",
    "xml",
    "externalDocs",
    "example",
    "deprecated",
):
    MATRIX.append(  # noqa: PERF401
        _inventory(
            "oas-schema-" + field,
            OAS + "3.2.1.html#schema-object",
            "3.2.1",
            "schema mapper and runtime validator",
            field,
        )
    )

for section, fields in {
    "reference-object": ("$ref", "summary", "description", "sibling handling"),
    "parameter-object": (
        "name",
        "in",
        "required",
        "deprecated",
        "allowEmptyValue",
        "style",
        "explode",
        "allowReserved",
        "schema",
        "content",
        "example",
        "examples",
    ),
    "media-type-object": (
        "schema",
        "example",
        "examples",
        "encoding",
        "itemSchema",
        "prefixEncoding",
        "itemEncoding",
    ),
    "encoding-object": (
        "contentType",
        "headers",
        "style",
        "explode",
        "allowReserved",
        "encoding",
        "prefixEncoding",
        "itemEncoding",
    ),
    "serialization": (
        "path simple",
        "path label",
        "path matrix",
        "query form",
        "query spaceDelimited",
        "query pipeDelimited",
        "query deepObject",
        "header simple",
        "cookie form",
        "querystring",
        "percent encoding",
        "reserved characters",
    ),
}.items():
    for field in fields:
        MATRIX.append(  # noqa: PERF401
            _inventory(
                "oas-" + section + "-" + field.replace(" ", "-"),
                OAS
                + "3.2.1.html#"
                + (
                    "appendix-c-using-rfc6570-based-serialization"
                    if section == "serialization"
                    else section
                ),
                "3.2.1",
                "parser, mapper and HTTP serializer",
                field,
            )
        )

for section, concepts in {
    "appendix-b-data-type-conversion": (
        "primitive text conversion",
        "null conversion",
        "structured value conversion",
    ),
    "appendix-c-using-rfc6570-based-serialization": (
        "URI template expansion",
        "multiple query parameters",
        "style explode combinations",
    ),
    "appendix-d-serializing-headers-and-cookies": (
        "header escaping",
        "cookie escaping",
    ),
    "appendix-e-percent-encoding-and-form-media-types": (
        "percent encoding",
        "form delimiters",
        "reserved characters",
    ),
    "appendix-f-examples-of-base-uri-determination-and-reference-resolution": (
        "base URI",
        "relative references",
    ),
    "appendix-g-parsing-and-resolution-guidance": (
        "document parsing",
        "reference resolution",
    ),
}.items():
    for concept in concepts:
        MATRIX.append(  # noqa: PERF401
            _inventory(
                "oas-" + section + "-" + concept.replace(" ", "-"),
                OAS + "3.2.1.html#" + section,
                "3.2.1",
                "parser and HTTP serializer",
                concept,
                reason="Applicable where the referenced appendix guidance describes the selected input or output.",
            )
        )
