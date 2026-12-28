'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { setTimeout: sleep } = require('node:timers/promises');

const INSTANCE = 'i-06ef89ca10bd87c7f';
const REGION = 'ap-south-1';
const AWS_IMAGE = 'public.ecr.aws/aws-cli/aws-cli:2.42.4';

function payload(tag, apply = false) {
  if (!/^\d+$/.test(tag || '')) throw new Error('A numeric image tag is required');
  const source = fs.readFileSync(path.join(__dirname, 'ec2-deploy.py'));
  const command = `python3 -c "import base64; exec(compile(base64.b64decode('${source.toString('base64')}'), '<jenkins-ec2-deploy>', 'exec'))" --image-tag ${tag}${apply ? ' --apply' : ''}`;
  return { DocumentName: 'AWS-RunShellScript', InstanceIds: [INSTANCE],
    Comment: `NovaBank ${apply ? 'approved deployment' : 'read-only preflight'} build ${tag}`,
    TimeoutSeconds: 120, Parameters: { commands: [command], executionTimeout: ['1200'] } };
}

function cliArgs(args) {
  return ['run', '--rm', '-i', '--read-only', '--cap-drop', 'ALL',
    '--security-opt', 'no-new-privileges', '--memory', '192m', '--pids-limit', '64',
    '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m,mode=1777',
    '-e', 'AWS_EC2_METADATA_DISABLED=true', '-e', 'AWS_PAGER=',
    '--entrypoint', '/bin/sh', AWS_IMAGE, '-c',
    'umask 077; cat > /tmp/credentials; export AWS_SHARED_CREDENTIALS_FILE=/tmp/credentials; exec aws "$@"',
    'aws', ...args, '--region', REGION, '--output', 'json', '--no-cli-pager'];
}

function aws(args, credentials, run = spawnSync) {
  // Pass the dedicated credential file through stdin into a private tmpfs, never Docker args,
  // environment variables, a host bind mount, console output or the SSM command payload.
  const result = run('docker', cliArgs(args), { input: credentials, encoding: 'utf8',
    timeout: 90000, maxBuffer: 4 * 1024 * 1024, stdio: ['pipe', 'pipe', 'pipe'] });
  if (result.error || result.status !== 0) {
    if ((result.stderr || '').includes('InvocationDoesNotExist')) return null;
    throw new Error('AWS CLI request failed or timed out; raw output withheld');
  }
  try { return JSON.parse(result.stdout); }
  catch { throw new Error('AWS CLI returned an invalid response'); }
}

async function deploy({ tag, apply = false, credentials, call = args => aws(args, credentials),
  wait = sleep, log = console.log } = {}) {
  const request = payload(tag, apply);
  const nodes = call(['ssm', 'describe-instance-information', '--filters', `Key=InstanceIds,Values=${INSTANCE}`]);
  if (!nodes?.InstanceInformationList?.some(n => n.InstanceId === INSTANCE && n.PingStatus === 'Online')) {
    throw new Error('The existing EC2 instance is not online in SSM');
  }
  const response = call(['ssm', 'send-command', '--cli-input-json', JSON.stringify(request)]);
  const id = response?.Command?.CommandId;
  if (!/^[0-9a-f-]{36}$/.test(id || '')) throw new Error('SSM did not return a valid command ID');
  log(`SSM ${apply ? 'deployment' : 'read-only preflight'} submitted: ${id}`);
  for (let i = 0; i < 132; i++) {
    await wait(10000);
    const result = call(['ssm', 'get-command-invocation', '--command-id', id, '--instance-id', INSTANCE]);
    if (!result || ['Pending', 'InProgress', 'Delayed'].includes(result.Status)) continue;
    const marker = apply ? 'NOVABANK_DEPLOY_OK:' : 'NOVABANK_PREFLIGHT_OK:';
    if (result.Status !== 'Success' || result.ResponseCode !== 0 || !(result.StandardOutputContent || '').includes(marker)) {
      throw new Error('EC2 deployment/preflight did not succeed. Inspect the private backup and SSM command; no automatic rollback was attempted.');
    }
    // Print only known progress markers, never arbitrary remote stdout/stderr.
    log(apply ? 'EC2 deployment verified: HTTPS/API healthy; MySQL and configuration baselines unchanged.' : 'EC2 read-only preflight passed; no deployment performed.');
    return;
  }
  throw new Error('SSM observation timed out; command state is uncertain. Inspect the command before retrying.');
}

if (require.main === module) {
  const args = process.argv.slice(2);
  const tag = args[1]; const mode = args[2];
  if (args[0] !== '--image-tag' || args.length !== 3 || !['--apply', '--check-only', '--render-check-only'].includes(mode)) {
    console.error('Usage: node scripts/deploy-ec2.cjs --image-tag BUILD_NUMBER --check-only|--apply|--render-check-only');
    process.exitCode = 1;
  } else {
    try {
      if (mode === '--render-check-only') console.log(JSON.stringify(payload(tag, false)));
      else {
        const file = process.env.AWS_DEPLOY_CREDENTIAL_FILE;
        if (!file) throw new Error('Dedicated Jenkins secret-file credential aws-ec2-deploy is required');
        const credentials = fs.readFileSync(file);
        deploy({ tag, apply: mode === '--apply', credentials }).catch(error => {
          console.error(error.message); process.exitCode = 1;
        });
      }
    } catch { console.error('Invalid deployment input or unavailable dedicated credential file; details withheld'); process.exitCode = 1; }
  }
}
module.exports = { payload, cliArgs, aws, deploy, INSTANCE, REGION, AWS_IMAGE };
