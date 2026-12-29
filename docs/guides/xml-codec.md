# XML request bodies

XML request bodies use the codec when XML is declared and selected. The XML codec maps supported OpenAPI schemas to XML documents. It supports element and attribute names, namespace IRIs and prefixes, scalar values, nested objects, wrapped and unwrapped arrays, and explicit `text` and `cdata` nodes. The OpenAPI 3.0 and 3.1 `attribute` and `wrapped` fields are also supported. A schema for an inline document root must specify `xml.name`; a local component reference may use the component name.

For example, this schema represents a `person` element with an `id` attribute and repeated `pet` elements:

```yaml
type: object
xml:
  name: person
properties:
  id:
    type: integer
    xml:
      nodeType: attribute
  pets:
    type: array
    items:
      type: string
      xml:
        name: pet
```

The codec escapes XML text and attribute values and supports explicit CDATA nodes. Generated XML is limited to one megabyte, 10,000 nodes and a depth of 64.

The codec intentionally accepts a subset of XML layouts. Schemas need explicit supported scalar, object or array types; objects use named properties and local, acyclic component references. Schema composition, reference siblings, dynamic properties, `null`, ordered tuples, mixed text properties, and arrays without element items are unsupported. Unwrapped root arrays are unsupported because an XML document needs one root element. Empty unwrapped request arrays are rejected because they have no distinct XML representation from an absent property. Unknown object properties are rejected rather than discarded. Names use a conservative ASCII subset of XML names. Namespaced attributes require a prefix. CDATA values containing `]]>` or carriage returns, and empty explicit text values, are rejected. XML 1.1 documents are not supported.

See the [OpenAPI XML Object](https://spec.openapis.org/oas/v3.2.1.html#xml-object) for schema conventions and the [XML media type registry](https://spec.openapis.org/registry/media-type/xml) for version differences.
