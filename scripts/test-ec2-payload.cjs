'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
// Tests run with synthetic fixtures in an isolated local container, never against EC2 or MySQL.
const files = {};
for (const name of ['ec2-deploy.py', 'test_ec2_deploy.py']) files[name] = fs.readFileSync(path.join(__dirname, name), 'utf8');
const bootstrap = `import json,sys,tempfile,pathlib,subprocess
files=json.load(sys.stdin)
with tempfile.TemporaryDirectory() as directory:
 for name,content in files.items():
  pathlib.Path(directory,name).write_text(content,encoding='utf-8')
 result=subprocess.run([sys.executable,'-B',str(pathlib.Path(directory,'test_ec2_deploy.py'))])
 sys.exit(result.returncode)
`;
const result = spawnSync('docker', ['run', '--rm', '-i', '--network', 'none', '--read-only',
  '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--user', '65534:65534',
  '--memory', '128m', '--pids-limit', '64', '--tmpfs', '/tmp:rw,noexec,nosuid,size=32m,mode=1777',
  'python:3.12-alpine', 'python', '-B', '-c', bootstrap],
  { input: JSON.stringify(files), encoding: 'utf8', timeout: 180000, stdio: ['pipe', 'inherit', 'inherit'] });
if (result.error || result.status !== 0) {
  console.error('EC2 payload fixture tests failed or timed out'); process.exitCode = 1;
}
