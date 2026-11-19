import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import net from 'node:net';
import path from 'node:path';
import { promisify } from 'node:util';

const execute = promisify(execFile);
const cwd = path.resolve(import.meta.dirname, '..');

for (const mode of ['production', 'development']) test(`occupied port in ${mode} exits cleanly and leaves its owner running`, async () => {
  const owner = net.createServer();
  await new Promise<void>(resolve => owner.listen(0, '127.0.0.1', resolve));
  const port = (owner.address() as net.AddressInfo).port;
  try {
    await assert.rejects(execute(process.execPath, ['server.ts', '--port', String(port)], {
      cwd, env: { ...process.env, NODE_ENV: mode }, timeout: 15000, windowsHide: true,
    }), (error: any) => {
      assert.equal(error.code, 1);
      assert.match(error.stderr, /npm.cmd run dev -- --port/);
      assert.doesNotMatch(error.stderr, /Unhandled 'error' event/);
      assert.doesNotMatch(error.stderr, /configLoader/);
      assert.ok(owner.listening);
      return true;
    });
  } finally {
    await new Promise<void>((resolve, reject) => owner.close(error => error ? reject(error) : resolve()));
  }
});

test('invalid port fails before creating Vite or opening a listener', async () => {
  await assert.rejects(execute(process.execPath, ['server.ts', '--port', 'invalid'], {
    cwd, timeout: 15000, windowsHide: true,
  }), (error: any) => {
    assert.equal(error.code, 1);
    assert.match(error.stderr, /1024.*65535/);
    assert.doesNotMatch(error.stderr, /configLoader/);
    return true;
  });
});
