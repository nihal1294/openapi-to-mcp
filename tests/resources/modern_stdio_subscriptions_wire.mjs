import { spawn } from 'node:child_process';

const child = spawn(process.execPath, ['build/index.js'], {
  env: { ...process.env, TARGET_API_BASE_URL: 'http://127.0.0.1:12345' },
  stdio: ['pipe', 'pipe', 'pipe'],
});
let buffer = '';
const messages = [];
let resolveLine;
const lines = [];
child.stdout.setEncoding('utf8');
child.stdout.on('data', (chunk) => {
  buffer += chunk;
  while (buffer.includes('\n')) {
    const index = buffer.indexOf('\n');
    const line = buffer.slice(0, index);
    buffer = buffer.slice(index + 1);
    if (line.trim()) {
      const message = JSON.parse(line);
      messages.push(message);
      if (resolveLine) { const resolve = resolveLine; resolveLine = undefined; resolve(message); }
      else lines.push(message);
    }
  }
});
const nextMessage = async (predicate) => {
  const existing = lines.findIndex(predicate);
  if (existing >= 0) return lines.splice(existing, 1)[0];
  return await Promise.race([
    new Promise((resolve) => { resolveLine = (message) => predicate(message) ? resolve(message) : resolveLine; }),
    new Promise((_, reject) => setTimeout(() => reject(Error('timed out waiting for stdio subscription message')), 5000)),
  ]);
};
const send = (message) => child.stdin.write(`${JSON.stringify(message)}\n`);
const meta = {
  'io.modelcontextprotocol/protocolVersion': '2026-07-28',
  'io.modelcontextprotocol/clientCapabilities': {},
  'io.modelcontextprotocol/clientInfo': { name: 'modern-stdio-subscription-test', version: '1' },
};
try {
  send({ jsonrpc: '2.0', id: 1, method: 'server/discover', params: { _meta: meta } });
  const discover = await nextMessage((message) => message.id === 1);
  if (discover.error || !discover.result.supportedVersions.includes('2026-07-28')) throw Error(`modern discover failed: ${JSON.stringify(discover)}`);
  send({ jsonrpc: '2.0', id: 2, method: 'subscriptions/listen', params: { _meta: meta, notifications: { resourceSubscriptions: ['example://one'] } } });
  const ack = await nextMessage((message) => message.method === 'notifications/subscriptions/acknowledged');
  if (!ack.params.notifications.resourceSubscriptions.includes('example://one')) throw Error('modern stdio subscription was not honored');
  const update = await nextMessage((message) => message.method === 'notifications/resources/updated');
  if (update.params.uri !== 'example://one') throw Error('modern stdio resource update URI mismatch');
} finally {
  child.stdin.end();
  await new Promise((resolve) => child.once('exit', resolve));
}
