"""Multipart integration-test document."""


def multipart_spec() -> dict:
    return {
        "openapi": "3.2.1",
        "info": {"title": "Multipart", "version": "1"},
        "paths": {
            "/upload": {
                "post": {
                    "operationId": "upload",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "multipart/form-data": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "note": {"type": "string"},
                                        "label": {"type": "string"},
                                        "styled": {"type": "string"},
                                        "encoded": {
                                            "type": "string",
                                            "contentEncoding": "base64",
                                        },
                                        "bundles": {
                                            "type": "array",
                                            "items": {
                                                "type": "array",
                                                "prefixItems": [
                                                    {"type": "string"},
                                                    {},
                                                    {
                                                        "type": "string",
                                                        "contentEncoding": "base64",
                                                    },
                                                ],
                                                "items": {
                                                    "type": "string",
                                                    "contentEncoding": "base64",
                                                },
                                            },
                                        },
                                        "files": {
                                            "type": "array",
                                            "items": {},
                                        },
                                    },
                                    "required": ["files"],
                                },
                                "encoding": {
                                    "label": {"contentType": "application/json"},
                                    "encoded": {"contentType": "application/json"},
                                    "styled": {
                                        "style": "form",
                                        "contentType": "application/json",
                                        "allowReserved": True,
                                    },
                                    "bundles": {
                                        "contentType": "multipart/mixed",
                                        "prefixEncoding": [
                                            {},
                                            {"contentType": "image/png"},
                                            {"contentType": "application/json"},
                                        ],
                                        "itemEncoding": {
                                            "contentType": "application/json"
                                        },
                                    },
                                    "files": {
                                        "contentType": "image/png",
                                        "headers": {
                                            "X-Static": {
                                                "schema": {
                                                    "type": "string",
                                                    "const": "ok",
                                                }
                                            }
                                        },
                                    },
                                },
                            }
                        },
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }
