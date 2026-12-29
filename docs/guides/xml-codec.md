# XML request and response bodies

XML request bodies use the codec when XML is declared and selected. XML response conversion is opt-in: set `x-mcp-xml: true` on the response Media Type Object. The XML codec maps supported OpenAPI schemas to XML documents. It supports element and attribute names, namespace IRIs and prefixes, scalar values, nested objects, wrapped and unwrapped arrays, and explicit `text` and `cdata` nodes. The OpenAPI 3.0 and 3.1 `attribute` and `wrapped` fields are also supported. A schema for an inline document root must specify `xml.name`; a local component reference may use the component name.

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

XML parsing matches elements and attributes by local name and namespace, independent of the prefix used in the response. The codec escapes XML text and attribute values and retains CDATA for explicit CDATA nodes. It rejects document type declarations, malformed XML and unknown elements or attributes. Responses are limited to one megabyte, 10,000 nodes and a depth of 64; generated input is subject to the same byte and node limits.

When runtime validation is disabled, XML responses remain text. With validation enabled, the codec exposes structured data only if it satisfies the projected response schema; otherwise it retains the response as text. Responses declaring a non-UTF-8 charset remain text and are decoded using that charset when supported; an XML encoding declaration or UTF-16 byte-order mark is used if the HTTP charset is absent. Malformed bytes use replacement decoding with the selected charset. Unknown charsets use replacement UTF-8 decoding; either fallback can lose information.

The codec intentionally accepts a subset of XML layouts. Schemas need explicit supported scalar, object or array types; objects use named properties and local, acyclic component references. Schema composition, reference siblings, dynamic properties, `null`, ordered tuples, mixed text properties, and arrays without element items are unsupported. Unwrapped root arrays are unsupported because an XML document needs one root element. Empty unwrapped request arrays are rejected because they have no distinct XML representation from an absent property. Unknown object properties are rejected rather than discarded. Names use a conservative ASCII subset of XML names. Namespaced attributes require a prefix. CDATA values containing `]]>` or carriage returns, and empty explicit text values, are rejected. XML 1.1 documents are not supported.

A missing unwrapped array is omitted when decoding, and a missing wrapped array is distinct from an empty wrapper. Text and CDATA fields are intended for a single explicit content property per object; XML containing unmodeled elements or attributes cannot be converted to structured data. Use JSON or a different XML representation where these restrictions do not fit.

See the [OpenAPI XML Object](https://spec.openapis.org/oas/v3.2.1.html#xml-object) for schema conventions and the [XML media type registry](https://spec.openapis.org/registry/media-type/xml) for version differences.
