# Generated input schema validation

Generated servers validate tool arguments against the generated input schema by
default using JSON Schema draft 2020-12. Disable validation with
`--runtime-validation none`. Validation is performed before the upstream API
call. The generated schema is a conversion of the source schema, so validation
is limited to the keywords the converter preserves; it is not a general-purpose
validator for the original OpenAPI document.

The converter preserves positional `prefixItems` and schema or boolean `items`
tails, `contains` with `minContains` and `maxContains`, `unevaluatedItems`,
`unevaluatedProperties`, `if`/`then`/`else`, `dependentRequired`, and
`dependentSchemas`. On OpenAPI 3.1 and later, type-specific keywords do not add
an implicit type assertion. Boolean schemas are supported. OpenAPI 3.0
`nullable` is converted to a nullable type where applicable.

`format` and `discriminator` are retained as annotations. The generated runtime
does not add a format assertion vocabulary or validate formats; discriminator
does not replace the schema's own composition assertions.

The mapper inlines ordinary local JSON Pointers and unambiguous static anchors.
For recursive OpenAPI 3.1 and 3.2 inputs, recursion through a child value
can use a reference into the enclosing tool's `$defs`. Each tool owns its
definitions. Analysis is limited to 4,096 nodes and 64 definitions. Cycles
that revisit the same instance without descending and legacy recursive inputs
produce diagnostics.

Within a single schema resource without `$id` boundaries, a unique local
`$dynamicAnchor` and a `$dynamicRef` naming it are supported. With no overriding
anchor, the generated schema uses an equivalent local reference into the tool's
`$defs`. Ambiguous or shadowed anchors, cross-document or pointer-form dynamic
references, `$id` resource boundaries, and dynamic cycles that do not descend
to a child value produce diagnostics. External schema references must be
bundled before generation.

The converter checks dialect declarations in schema positions and supports
JSON Schema 2020-12 and the supported OpenAPI 3.1 and 3.2 dialects. It does not
fetch schemas or references over the network.
