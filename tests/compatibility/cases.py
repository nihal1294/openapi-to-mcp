"""Representative response schemas and payloads for compatibility probes."""

from typing import Any

OBJECT = {
    "type": "object",
    "properties": {"name": {"type": "string"}},
    "required": ["name"],
}

# Each tuple contains a case id, OpenAPI version, response schema, valid
# responses, and invalid responses. Directional cases use response semantics.
CASES: list[tuple[str, str, dict[str, Any], list[Any], list[Any]]] = [
    ("object-30", "3.0.4", OBJECT, [{"name": "ok"}], [{}]),
    ("object-31", "3.1.2", OBJECT, [{"name": "ok"}], [{}]),
    ("object-32", "3.2.1", OBJECT, [{"name": "ok"}], [{}]),
    (
        "pattern-closed",
        "3.1.2",
        {
            "type": "object",
            "patternProperties": {"^x": {"type": "string"}},
            "additionalProperties": False,
        },
        [{"x1": "ok"}],
        [{"x1": 2}, {"other": "no"}],
    ),
    (
        "tuple",
        "3.1.2",
        {
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "prefixItems": [{"type": "string"}],
                    "items": False,
                }
            },
            "required": ["value"],
        },
        [{"value": ["ok"]}],
        [{"value": [1]}, {"value": ["ok", "extra"]}],
    ),
    (
        "object-counts",
        "3.1.2",
        {"type": "object", "minProperties": 1, "maxProperties": 2},
        [{"a": 1}],
        [{}, {"a": 1, "b": 2, "c": 3}],
    ),
    (
        "dependent-required",
        "3.1.2",
        {"type": "object", "dependentRequired": {"a": ["b"]}},
        [{}, {"a": 1, "b": 2}],
        [{"a": 1}],
    ),
    (
        "write-only-response",
        "3.0.4",
        {
            "type": "object",
            "properties": {"secret": {"type": "string", "writeOnly": True}},
            "required": ["secret"],
        },
        [{}],
        [{"secret": 1}],
    ),
    (
        "read-only-response",
        "3.0.4",
        {
            "type": "object",
            "properties": {"id": {"type": "string", "readOnly": True}},
            "required": ["id"],
        },
        [{"id": "1"}],
        [{}, {"id": 1}],
    ),
    (
        "annotation-control-31",
        "3.1.2",
        {
            "type": "object",
            "properties": {"secret": {"type": "string", "writeOnly": True}},
            "required": ["secret"],
        },
        [{"secret": "ok"}],
        [{}, {"secret": 1}],
    ),
]
