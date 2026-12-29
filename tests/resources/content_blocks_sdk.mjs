import assert from 'node:assert/strict';
import { specTypeSchemas } from '@modelcontextprotocol/server';
import {
  textContent, imageContent, audioContent, resourceLink,
  embeddedTextResource, embeddedBlobResource,
} from './build/runtime/content_blocks.js';

const annotations = { audience: ['user'], priority: 0.5 };
const meta = { source: 'application' };
const blocks = [
  textContent('hello', { annotations, meta }),
  imageContent(Uint8Array.from([0, 255]), 'image/png'),
  audioContent(Uint8Array.from([1, 2]), 'audio/wav'),
  resourceLink({ uri: 'https://example.test/item', name: 'item', title: 'Item', mimeType: 'text/plain', size: 2 }),
  embeddedTextResource('ok', { uri: 'urn:example:text', mimeType: 'text/plain', resourceMeta: { revision: 1 } }),
  embeddedBlobResource(Uint8Array.from([0, 255]), { uri: 'urn:example:blob', mimeType: 'application/octet-stream' }),
];
for (const block of blocks) {
  assert.equal(specTypeSchemas.ContentBlock['~standard'].validate(block).issues, undefined);
}
assert.equal(blocks[1].data, 'AP8=');
assert.equal(blocks[5].resource.blob, 'AP8=');
annotations.audience.push('assistant');
meta.source = 'changed';
assert.deepEqual(blocks[0].annotations.audience, ['user']);
assert.equal(blocks[0]._meta.source, 'application');
assert.throws(() => imageContent(Uint8Array.of(1), 'text/plain'));
assert.throws(() => audioContent(Uint8Array.of(1), 'audio/wav;bad'));
assert.throws(() => resourceLink({ uri: '/relative', name: 'item' }));
assert.throws(() => resourceLink({ uri: 'https://example.test/', name: 'item', size: -1 }));
assert.throws(() => textContent('x', { annotations: { priority: 2 } }));
assert.throws(() => textContent('x', { meta: { bad: Infinity } }));
assert.throws(() => imageContent(new Uint8Array(1024 * 1024 + 1), 'image/png'));
