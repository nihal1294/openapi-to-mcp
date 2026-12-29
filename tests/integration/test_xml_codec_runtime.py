"""Exercise the XML codec using its generated TypeScript and real DOM parser."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from jinja2 import Template

from openapi_to_mcp.common.xml_codec import normalize_xml_schema


@pytest.mark.skipif(
    not shutil.which("npm") or not shutil.which("node"), reason="Node and npm required"
)
def test_xml_codec_runtime(tmp_path: Path) -> None:
    schema = {
        "type": "object",
        "xml": {"name": "person", "namespace": "urn:person"},
        "properties": {
            "id": {"type": "integer", "xml": {"nodeType": "attribute"}},
            "name": {
                "type": "string",
                "xml": {"namespace": "urn:names", "prefix": "n"},
            },
            "pets": {
                "type": "array",
                "xml": {"nodeType": "element"},
                "items": {"type": "string", "xml": {"name": "pet"}},
            },
            "note": {"type": "string"},
        },
    }
    meta = normalize_xml_schema({"openapi": "3.2.1"}, schema)
    (tmp_path / "package.json").write_text('{"type":"module"}')
    source = (
        Path(__file__).resolve().parents[2]
        / "openapi_to_mcp/templates/src/runtime/xml_codec.ts.j2"
    )
    (tmp_path / "xml_codec.ts").write_text(source.read_text())
    template = source.with_name("response_codec.ts.j2").read_text()
    for mode in ("input", "none"):
        (tmp_path / f"response_codec_{mode}.ts").write_text(
            Template(template).render(runtime_validation=mode)
        )
    (tmp_path / "response.ts").write_text(
        "import type { XmlMetadata } from './xml_codec.js';\n"
        "export interface ResponseMediaMetadata { status: string; mediaType: string; "
        "xml?: XmlMetadata; xmlSchema?: Record<string, unknown>; "
        "itemSchema?: Record<string, unknown>; itemSchemaUnsupported?: boolean; }\n"
    )
    (tmp_path / "errors.ts").write_text(
        "export function createToolExecutionError(...args: unknown[]): Error "
        "{ return new Error(String(args[0])); }\n"
    )
    subprocess.run(  # noqa: S603
        [
            shutil.which("npm"),
            "install",
            "--no-audit",
            "--no-fund",
            "--ignore-scripts",
            "@xmldom/xmldom@0.9.12",
            "typescript@5.9.3",
            "@types/node@24",
            "ajv@8.21.0",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    subprocess.run(  # noqa: S603
        [
            str(tmp_path / "node_modules/.bin/tsc"),
            "--strict",
            "--noUncheckedIndexedAccess",
            "--skipLibCheck",
            "--target",
            "ES2022",
            "--module",
            "NodeNext",
            "--moduleResolution",
            "NodeNext",
            "--types",
            "node",
            "xml_codec.ts",
            "response_codec_input.ts",
            "response_codec_none.ts",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    (tmp_path / "metadata.json").write_text(json.dumps(meta))
    script = r"""
const assert = require('node:assert/strict');
(async () => {
const { encodeXml, decodeXml } = await import('./xml_codec.js');
const metadata = require('./metadata.json');
const validated = await import('./response_codec_input.js');
const unvalidated = await import('./response_codec_none.js');
const media = {status:'200', mediaType:'application/xml', xml:metadata, xmlSchema:{
  type:'object', required:['note'], properties:{note:{type:'string', enum:['allowed']}}
}};
for (const [body, expected] of [['<person xmlns="urn:person"><note xmlns="">allowed</note></person>',true],
  ['<person xmlns="urn:person"/>', false],
  ['<person xmlns="urn:person"><note xmlns="">wrong</note></person>', false]]) {
  const bytes = Buffer.from(body);
  const result = validated.decodeResponseBytes(bytes, media, 'application/xml');
  assert.equal(result.structured, expected);
  if (!expected) assert.equal(result.value, body);
  assert.equal(unvalidated.decodeResponseBytes(bytes, media, 'application/xml').structured, false);
}

const input = { id: 7, name: '<&', pets: ['cat', 'dog'], note: 'test' };
const xml = encodeXml(input, metadata);
assert.match(xml, /xmlns="urn:person"/);
assert.match(xml, /xmlns:n="urn:names"/);
assert.match(xml, /<note xmlns="">test<\/note>/);
assert.deepEqual(JSON.parse(JSON.stringify(decodeXml(xml, metadata))), input);
for (const bad of [
  '<!DOCTYPE person [<!ENTITY x SYSTEM "file:///etc/passwd">]><person xmlns="urn:person">&x;</person>',
  '<person xmlns="urn:person"><oops/></person>',
  '<person xmlns="urn:person"><note xmlns="">x</person>',
  '<person xmlns="urn:person" secret="x"/>',
  '<person xmlns="urn:person">' + '<x>'.repeat(100) + '</x>'.repeat(100) + '</person>',
  'x'.repeat(1000001),
]) assert.throws(() => decodeXml(bad, metadata));
assert.throws(() => encodeXml({ note: '\u0001' }, metadata));
const literal = '&lt; & <tag> \r \u0085 \u2028';
const escaped = encodeXml({ note: literal }, metadata);
assert.match(escaped, /&amp;lt;/);
assert.equal(decodeXml(escaped, metadata).note, literal);
assert.throws(() => decodeXml('<?xml version="1.1"?><person xmlns="urn:person"/>', metadata));
assert.throws(() => encodeXml({ extra: 'unexpected' }, metadata));
const textMeta = {kind:'object',node:'element',name:'root',namespace:null,prefix:null,properties:{
  id:{kind:'integer',node:'attribute',name:'id',namespace:null,prefix:null},
  text:{kind:'string',node:'cdata',name:null,namespace:null,prefix:null}
}};
const textXml = encodeXml({id:1,text:'<hello>'}, textMeta);
assert.match(textXml, /<!\[CDATA\[<hello>\]\]>/);
assert.deepEqual(JSON.parse(JSON.stringify(decodeXml(textXml, textMeta))), {id:1,text:'<hello>'});
assert.throws(() => encodeXml({id:1,text:']]>'}, textMeta));
assert.throws(() => encodeXml({id:1,text:'\r'}, textMeta));
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    (tmp_path / "check.cjs").write_text(script)
    subprocess.run(  # noqa: S603
        [shutil.which("node"), "check.cjs"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
