process.env.TARGET_API_BASE_URL = 'http://127.0.0.1:12345';
const { createMcpHandler } = await import('@modelcontextprotocol/server');
const { OpenApiMcpServer } = await import('./build/server.js');

const handler = createMcpHandler(() => new OpenApiMcpServer().server, { legacy: 'reject' });
const response = await handler.fetch(new Request('http://localhost/mcp', {
  method: 'POST',
  headers: {
    'content-type': 'application/json',
    accept: 'application/json, text/event-stream',
    'MCP-Protocol-Version': '2026-07-28',
    'Mcp-Method': 'subscriptions/listen',
  },
  body: JSON.stringify({
    jsonrpc: '2.0', id: 41, method: 'subscriptions/listen',
    params: { _meta: {
      'io.modelcontextprotocol/protocolVersion': '2026-07-28',
      'io.modelcontextprotocol/clientCapabilities': {},
      'io.modelcontextprotocol/clientInfo': { name: 'subscription-test', version: '1' },
    }, notifications: { toolsListChanged: true } },
  }),
}));
if (!response.ok || !response.body) throw Error(`listen failed: ${response.status}`);
const reader = response.body.getReader();
const readUntil = async (needle) => {
  let text = '';
  for (let i = 0; i < 20 && !text.includes(needle); i++) {
    const next = await Promise.race([
      reader.read(),
      new Promise((_, reject) => setTimeout(() => reject(Error(`timed out waiting for ${needle}`)), 5000)),
    ]);
    if (next.done) throw Error(`stream ended before ${needle}`);
    text += new TextDecoder().decode(next.value);
  }
  return text;
};
const ack = await readUntil('notifications/subscriptions/acknowledged');
if (!ack.includes('toolsListChanged')) throw Error('ack did not echo honored filter');
await handler.notify.toolsChanged();
const changed = await readUntil('notifications/tools/list_changed');
if (!changed.includes('subscriptionId')) throw Error('change notification lacked subscription id');
if (changed.split('notifications/tools/list_changed').length - 1 !== 1) throw Error('duplicate tool-list notification');
await reader.cancel();
await handler.close();
