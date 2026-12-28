'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { payload, cliArgs, aws, deploy, INSTANCE, REGION, AWS_IMAGE } = require('./deploy-ec2.cjs');
const id = '12345678-1234-1234-1234-123456789abc';

test('preflight targets only the existing instance and is read-only by default', () => {
  const request = payload('18');
  assert.deepEqual(request.InstanceIds, [INSTANCE]);
  assert.equal(request.DocumentName, 'AWS-RunShellScript');
  assert.ok(!request.Parameters.commands[0].endsWith(' --apply'));
  assert.ok(payload('18', true).Parameters.commands[0].endsWith(' --apply'));
});
for (const value of ['latest', '', '18; exit 0', '../18']) {
  test(`reject invalid release tag ${JSON.stringify(value)}`, () => assert.throws(() => payload(value), /numeric/));
}
test('CLI helper has no host mounts, privileged capabilities or credential environment', () => {
  const args = cliArgs(['ssm', 'describe-instance-information']);
  assert.ok(args.includes(AWS_IMAGE) && args.includes(REGION));
  assert.ok(args.includes('--read-only') && args.includes('--tmpfs'));
  assert.ok(!args.includes('-v') && !args.includes('--mount') && !args.includes('--privileged'));
  assert.ok(!args.join(' ').includes('AWS_SECRET_ACCESS_KEY='));
});
test('credentials are passed through stdin only', () => {
  const secret = 'PRIVATE_TEST_ONLY';
  const result = aws(['sts', 'get-caller-identity'], secret, (program, args, options) => {
    assert.equal(program, 'docker'); assert.equal(options.input, secret);
    assert.ok(!args.join(' ').includes(secret));
    return { status: 0, stdout: '{"ok":true}' };
  });
  assert.deepEqual(result, { ok: true });
});
test('AWS stderr is not exposed on failure', () => {
  assert.throws(() => aws([], 'fixture', () => ({ status: 1, stderr: 'PRIVATE_TEST_ONLY' })),
    error => /withheld/.test(error.message) && !error.message.includes('PRIVATE_TEST_ONLY'));
});
test('eventual consistency is retried', () => {
  assert.equal(aws([], 'fixture', () => ({ status: 1, stderr: 'InvocationDoesNotExist' })), null);
});
function fixture(invocations, online = true) {
  const calls = [], logs = [];
  return { calls, logs, options: { tag: '18', wait: async () => {}, log: line => logs.push(line),
    call(args) {
      calls.push(args);
      if (args[1] === 'describe-instance-information') return { InstanceInformationList: [{ InstanceId: INSTANCE, PingStatus: online ? 'Online' : 'ConnectionLost' }] };
      if (args[1] === 'send-command') return { Command: { CommandId: id } };
      return invocations.length > 1 ? invocations.shift() : invocations[0];
    } } };
}
test('waits for successful preflight marker', async () => {
  const f = fixture([null, { Status: 'InProgress' }, { Status: 'Success', ResponseCode: 0, StandardOutputContent: 'NOVABANK_PREFLIGHT_OK:' }]);
  await deploy(f.options);
  assert.ok(f.logs.some(line => line.includes('no deployment performed')));
});
test('approved deployment requires the deployment marker', async () => {
  const f = fixture([{ Status: 'Success', ResponseCode: 0, StandardOutputContent: 'NOVABANK_DEPLOY_OK:' }]);
  await deploy({ ...f.options, apply: true });
  assert.ok(JSON.parse(f.calls.find(args => args[1] === 'send-command')[3]).Parameters.commands[0].endsWith(' --apply'));
});
test('offline target never receives SendCommand', async () => {
  const f = fixture([], false);
  await assert.rejects(deploy(f.options), /not online/);
  assert.equal(f.calls.length, 1);
});
test('failed remote execution never logs raw output', async () => {
  const f = fixture([{ Status: 'Failed', ResponseCode: 1, StandardOutputContent: 'PRIVATE_TEST_ONLY', StandardErrorContent: 'PRIVATE_TEST_ONLY' }]);
  await assert.rejects(deploy(f.options), /did not succeed/);
  assert.ok(f.logs.every(line => !line.includes('PRIVATE_TEST_ONLY')));
});
test('Success status without the expected verification marker is rejected', async () => {
  const f = fixture([{ Status: 'Success', ResponseCode: 0, StandardOutputContent: '' }]);
  await assert.rejects(deploy(f.options), /did not succeed/);
});
test('remote polling is bounded and uncertainty never triggers an automatic retry', async () => {
  const f = fixture([{ Status: 'InProgress' }]);
  await assert.rejects(deploy(f.options), /state is uncertain/);
  assert.equal(f.calls.filter(args => args[1] === 'send-command').length, 1);
  assert.equal(f.calls.filter(args => args[1] === 'get-command-invocation').length, 132);
});
