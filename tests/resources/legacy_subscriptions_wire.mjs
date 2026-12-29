process.env.TARGET_API_BASE_URL = 'http://127.0.0.1:12345';
const { InMemoryTransport } = await import('@modelcontextprotocol/server');
const { OpenApiMcpServer } = await import('./build/server.js');
const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
const instance = new OpenApiMcpServer();
const pending = new Map();
const messages = [];
clientTransport.onmessage = (message) => {
  messages.push(message);
  if (message.id !== undefined && pending.has(message.id)) {
    pending.get(message.id)(message);
    pending.delete(message.id);
  }
};
const request = async (id, method, params) => {
  const result = new Promise((resolve) => pending.set(id, resolve));
  await clientTransport.send({ jsonrpc: '2.0', id, method, params });
  return result;
};
await instance.server.connect(serverTransport);
await clientTransport.start();
const initialized = await request(1, 'initialize', {
  protocolVersion: '2025-11-25', clientInfo: { name: 'legacy-subscription-test', version: '1' }, capabilities: {},
});
if (initialized.error) throw Error(`initialize failed: ${JSON.stringify(initialized.error)}`);
if (!initialized.result.capabilities.resources.subscribe) throw Error('legacy subscribe capability missing');
await clientTransport.send({ jsonrpc: '2.0', method: 'notifications/initialized' });
messages.length = 0;
globalThis.emitCatalogChange({ kind: 'resource', uri: 'example://one' });
await new Promise(resolve => setTimeout(resolve, 50));
if (messages.some(message => message.method === 'notifications/resources/updated')) throw Error('unsolicited update');
const missing = await request(11, 'resources/subscribe', { uri: 'example://missing' });
if (!missing.error) throw Error('unknown resource accepted');
messages.length = 0;
const subscribed = await request(2, 'resources/subscribe', { uri: 'example://one' });
if (subscribed.error) throw Error(`subscribe failed: ${JSON.stringify(subscribed.error)}`);
messages.length = 0;
globalThis.emitCatalogChange({ kind: 'resource', uri: 'example://one' });
await new Promise(resolve => setTimeout(resolve, 50));
if (!messages.some((message) => message.method === 'notifications/resources/updated' && message.params.uri === 'example://one')) throw Error('subscribed resource update was not delivered');
messages.length = 0;
const unsubscribed = await request(3, 'resources/unsubscribe', { uri: 'example://one' });
if (unsubscribed.error) throw Error(`unsubscribe failed: ${JSON.stringify(unsubscribed.error)}`);
globalThis.emitCatalogChange({ kind: 'resource', uri: 'example://one' });
await new Promise(resolve => setTimeout(resolve, 50));
if (messages.some((message) => message.method === 'notifications/resources/updated')) throw Error('unsubscribed resource update leaked');
await clientTransport.close();
await instance.close();
