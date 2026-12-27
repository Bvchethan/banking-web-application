'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { verifyDeployment } = require('./verify-deployment.cjs');

function fixture(change = () => {}) {
  let clock = 0, probes = 0;
  const logs = [];
  const options = {
    imageTag: '15', timeoutMs: 30, intervalMs: 10,
    now: () => clock, wait: async ms => { clock += ms; }, log: line => logs.push(line),
    run(args) {
      const url = args.at(-1);
      const result = { status: 0, stdout: '', stderr: '' };
      if (args[0] === 'inspect') {
        result.stdout = ['backend', 'frontend'].map(name => JSON.stringify({
          id: name, image: `chethannn7/banking-${name}:15`, running: true,
          restarting: false, oomKilled: false, restarts: 0,
        })).join('\n');
      } else {
        result.stderr = '  HTTP/1.1 200 OK\n  Content-Type: application/json\n';
        if (url.endsWith('/actuator/health')) { probes++; result.stdout = '{"status":"UP"}'; }
        else if (url.endsWith('/api/customer/account')) {
          result.status = 1; result.stderr = '  HTTP/1.1 403 Forbidden\n';
        } else if (url.endsWith('.js')) {
          result.stdout = 'console.log("app");'; result.stderr = '  HTTP/1.1 200 OK\n  Content-Type: application/javascript\n';
        } else {
          result.stdout = '<div id="root"></div><script type="module" src="/assets/index-123.js"></script>';
          result.stderr = '  HTTP/1.1 200 OK\n  Content-Type: text/html\n';
        }
      }
      change(result, { args, url, probes });
      return result;
    },
  };
  return { options, logs, probes: () => probes };
}

test('healthy deployment requires three consecutive probes', async () => {
  const f = fixture(); await verifyDeployment(f.options); assert.equal(f.probes(), 3);
});
test('startup failure resets the healthy streak and may recover within the deadline', async () => {
  const f = fixture((r, c) => { if (c.url.endsWith('/actuator/health') && c.probes === 2) r.stdout = '{"status":"DOWN"}'; });
  await verifyDeployment({ ...f.options, timeoutMs: 60 }); assert.equal(f.probes(), 5);
});
for (const [name, change, reason] of [
  ['backend stays DOWN', (r, c) => { if (c.url.endsWith('/actuator/health')) r.stdout = '{"status":"DOWN"}'; }, /Backend health/],
  ['backend connection fails', (r, c) => { if (c.url.endsWith('/actuator/health')) { r.status = 1; r.stderr = ''; } }, /Backend health/],
  ['frontend serves default Nginx page', (r, c) => { if (c.url === 'http://127.0.0.1/') r.stdout = '<h1>Welcome to nginx</h1>'; }, /React entry/],
  ['frontend HTTP 500', (r, c) => { if (c.url === 'http://127.0.0.1/') r.stderr = 'HTTP/1.1 500 Error\n'; }, /React entry/],
  ['missing bundle falls back to HTML', (r, c) => { if (c.url.endsWith('.js')) r.stderr = 'HTTP/1.1 200 OK\nContent-Type: text/html\n'; }, /JavaScript bundle/],
  ['API proxy returns 502', (r, c) => { if (c.url.endsWith('/api/customer/account')) r.stderr = 'HTTP/1.1 502 Bad Gateway\n'; }, /API proxy/],
  ['API path returns SPA HTTP 200', (r, c) => { if (c.url.endsWith('/api/customer/account')) r.stderr = 'HTTP/1.1 200 OK\n'; }, /API proxy/],
  ['stopped backend', (r, c) => { if (c.args[0] === 'inspect') r.stdout = r.stdout.replace('"running":true', '"running":false'); }, /stopped/],
  ['restarting frontend', (r, c) => { if (c.args[0] === 'inspect') { const states = r.stdout.split('\n').map(JSON.parse); states[1].restarting = true; r.stdout = states.map(JSON.stringify).join('\n'); } }, /restarting/],
  ['old image still running', (r, c) => { if (c.args[0] === 'inspect') r.stdout = r.stdout.replace('backend:15', 'backend:14'); }, /image tag/],
]) {
  test(`fails after deadline: ${name}`, async () => {
    const f = fixture(change); await assert.rejects(verifyDeployment(f.options), reason);
  });
}
test('container replacement prevents three stable passes', async () => {
  let inspections = 0;
  const f = fixture((r, c) => { if (c.args[0] === 'inspect') r.stdout = r.stdout.replace('"id":"backend"', `"id":"backend-${Math.floor(inspections++ / 2)}"`); });
  await assert.rejects(verifyDeployment(f.options), /timed out/);
});
test('Docker timeout fails within the bounded retry window without printing private output', async () => {
  const f = fixture();
  f.options.run = () => { throw new Error('Docker command failed or timed out'); };
  await assert.rejects(verifyDeployment(f.options), /timed out/);
});
test('unhealthy HTTP bodies and Docker stderr are never logged', async () => {
  const privateMarker = 'PRIVATE_TEST_VALUE';
  const f = fixture((r, c) => { if (c.url.endsWith('/actuator/health')) { r.stdout = privateMarker; r.stderr = privateMarker; } });
  await assert.rejects(verifyDeployment(f.options), error => !error.message.includes(privateMarker));
  assert.ok(f.logs.every(line => !line.includes(privateMarker)));
});
test('numeric image tag is mandatory', async () => {
  const f = fixture(); await assert.rejects(verifyDeployment({ ...f.options, imageTag: '' }), /numeric/);
});
test('CLI returns a nonzero exit code on verification failure', () => {
  const result = spawnSync(process.execPath, [require.resolve('./verify-deployment.cjs'), '--image-tag', 'invalid'], { encoding: 'utf8' });
  assert.equal(result.status, 1); assert.match(result.stderr, /numeric deployment image tag/);
});
