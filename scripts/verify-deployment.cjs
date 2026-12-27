#!/usr/bin/env node
'use strict';

const { spawnSync } = require('node:child_process');
const { performance } = require('node:perf_hooks');
const { setTimeout: sleep } = require('node:timers/promises');

const containers = ['banking-backend', 'banking-frontend'];
const stateFormat = '{"id":{{json .Id}},"image":{{json .Config.Image}},' +
  '"running":{{json .State.Running}},"restarting":{{json .State.Restarting}},' +
  '"oomKilled":{{json .State.OOMKilled}},"restarts":{{json .RestartCount}}}';

function docker(args, budgetMs) {
  const result = spawnSync('docker', args, {
    encoding: 'utf8', timeout: Math.max(1, Math.min(10000, budgetMs)),
    maxBuffer: 4 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe'],
  });
  // Never print command output: HTTP error bodies and Docker errors may contain private data.
  if (result.error) throw new Error('Docker command failed or timed out');
  return result;
}

function readStates(run, budget, imageTag) {
  const result = run(['inspect', '--format', stateFormat, ...containers], budget());
  if (result.status !== 0) throw new Error('App containers could not be inspected');
  let states;
  try { states = result.stdout.trim().split('\n').map(line => JSON.parse(line)); }
  catch { throw new Error('App container state could not be read'); }
  if (states.length !== containers.length) throw new Error('App containers are missing');
  states.forEach((state, index) => {
    const name = containers[index];
    if (!state.running || state.restarting || state.oomKilled) {
      throw new Error(`${name} is stopped, restarting or OOM-killed`);
    }
    const expectedImage = `chethannn7/${index === 0 ? 'banking-backend' : 'banking-frontend'}:${imageTag}`;
    if (state.image !== expectedImage) throw new Error(`${name} is not using the requested image tag`);
  });
  return JSON.stringify(states.map(state => [state.id, state.restarts]));
}

function fetchFromFrontend(run, budget, url) {
  // Probe from the existing frontend container, on the actual Compose network. No helper image,
  // published monitoring endpoint, credentials or host networking configuration is required.
  const result = run(['exec', 'banking-frontend', 'wget', '-q', '-S', '-T', '5', '-O', '-', url], budget());
  const statuses = [...(result.stderr || '').matchAll(/HTTP\/\S+\s+(\d{3})\b/g)];
  const contentTypes = [...(result.stderr || '').matchAll(/content-type:\s*([^\r\n]+)/gi)];
  return {
    ok: result.status === 0,
    status: Number(statuses.at(-1)?.[1] || 0),
    contentType: contentTypes.at(-1)?.[1].trim().toLowerCase() || '',
    body: result.stdout || '',
  };
}

function probe(run, budget, imageTag) {
  const before = readStates(run, budget, imageTag);
  const health = fetchFromFrontend(run, budget, 'http://backend:8080/actuator/health');
  let up = false;
  try { up = JSON.parse(health.body).status === 'UP'; } catch { /* Retry during startup. */ }
  if (!health.ok || health.status !== 200 || !up) throw new Error('Backend health is not HTTP 200 with status UP');

  const page = fetchFromFrontend(run, budget, 'http://127.0.0.1/');
  const bundle = page.body.match(/<script\b[^>]*\bsrc=["'](\/assets\/[^"'?#]+\.js)["'][^>]*>/i)?.[1];
  if (!page.ok || page.status !== 200 || !page.contentType.startsWith('text/html') ||
      !/<div\b[^>]*\bid=["']root["']/i.test(page.body) || !bundle) {
    throw new Error('Frontend is not serving the built React entry page');
  }
  const asset = fetchFromFrontend(run, budget, `http://127.0.0.1${bundle}`);
  if (!asset.ok || asset.status !== 200 || !asset.body.trim() ||
      !/^(?:application|text)\/(?:javascript|ecmascript)(?:;|$)/.test(asset.contentType)) {
    throw new Error('Frontend JavaScript bundle is unavailable');
  }

  // An anonymous GET must reach Spring Security and be denied. This writes no customer data,
  // and catches broken /api routing as well as Nginx returning the SPA page for an API request.
  const api = fetchFromFrontend(run, budget, 'http://127.0.0.1/api/customer/account');
  if (![401, 403].includes(api.status)) throw new Error('Frontend API proxy is not reaching backend authorization');
  if (readStates(run, budget, imageTag) !== before) throw new Error('App containers changed or restarted during the check');
  return before;
}

async function verifyDeployment({ imageTag, timeoutMs = 180000, intervalMs = 5000,
  requiredPasses = 3, run = docker, now = () => performance.now(), wait = sleep,
  log = console.log } = {}) {
  if (!/^\d+$/.test(imageTag || '')) throw new Error('A numeric deployment image tag is required');
  const deadline = now() + timeoutMs;
  const budget = () => {
    const remaining = Math.floor(deadline - now());
    if (remaining <= 0) throw new Error('Deployment health-check deadline reached');
    return remaining;
  };
  let passes = 0, identity = null, lastFailure = 'No successful probe';
  while (now() < deadline) {
    try {
      const current = probe(run, budget, imageTag);
      passes = current === identity ? passes + 1 : 1;
      identity = current;
      lastFailure = 'Not enough consecutive healthy checks with unchanged containers';
      log(`Deployment healthy (${passes}/${requiredPasses} consecutive checks)`);
      if (passes >= requiredPasses) return;
    } catch (error) {
      passes = 0; identity = null; lastFailure = error.message;
      log(`Waiting for deployment: ${lastFailure}`);
    }
    const remaining = deadline - now();
    if (remaining > 0) await wait(Math.min(intervalMs, remaining));
  }
  throw new Error(`Deployment health checks timed out after ${timeoutMs / 1000}s. Last failure: ${lastFailure}`);
}

if (require.main === module) {
  const args = process.argv.slice(2);
  if (args.length !== 2 || args[0] !== '--image-tag') {
    console.error('Usage: node scripts/verify-deployment.cjs --image-tag BUILD_NUMBER');
    process.exitCode = 1;
  } else {
    verifyDeployment({ imageTag: args[1] }).catch(error => {
      console.error(error.message); process.exitCode = 1;
    });
  }
}

module.exports = { verifyDeployment };
