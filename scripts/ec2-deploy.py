"""SSM deployment payload for the existing EC2 host. Read-only unless --apply is supplied."""
import argparse
import copy
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path('/home/ec2-user/banking-app')
DOMAIN = 'novabanking.duckdns.org'
PROJECT = 'banking-app'
FILES = ['docker-compose.prod.yml', 'docker-compose.https.yml']
SERVICES = ('backend', 'frontend')
CRITICAL_ENV = ('DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USERNAME', 'DB_PASSWORD', 'JWT_SECRET')


class DeploymentStopped(Exception):
    pass


def require(condition, message):
    if not condition:
        raise DeploymentStopped(message)


def run(args, *, data=None, timeout=60, label='Command'):
    try:
        p = subprocess.run(args, input=data, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise DeploymentStopped(label + ' failed or timed out') from None
    require(p.returncode == 0, label + ' failed; raw output withheld')
    return p.stdout


def compose(*args, override=None):
    command = ['docker', 'compose', '--project-directory', str(ROOT), '-p', PROJECT]
    for name in FILES:
        command += ['-f', str(ROOT / name)]
    if override is not None:
        command += ['-f', '-']
    return run(command + list(args), data=json.dumps(override).encode() if override is not None else None,
               timeout=300, label='Production Compose command')


def inspect():
    return json.loads(run(['docker', 'inspect', 'banking-backend', 'banking-frontend', 'banking-mysql'], label='Container inspection'))


def environment(container):
    return dict(value.split('=', 1) for value in container['Config']['Env'] if '=' in value)


def mysql_dump(data_only=False, schema_only=False):
    # Passwords remain inside MySQL's existing container environment, never command arguments/output.
    flags = ('--no-create-info --skip-comments --skip-dump-date --order-by-primary --complete-insert --hex-blob'
             if data_only else '--no-data --skip-comments --skip-dump-date' if schema_only else '')
    shell = ('MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqldump -uroot --single-transaction --quick '
             '--skip-add-drop-table --skip-add-locks --skip-disable-keys --no-tablespaces '
             '--set-gtid-purged=OFF --skip-triggers ' + flags + ' "$MYSQL_DATABASE"')
    return run(['docker', 'exec', 'banking-mysql', 'sh', '-c', shell], timeout=120, label='Read-only MySQL dump')


def database_snapshot():
    mysql = inspect()[2]
    return {'container': mysql['Id'],
            'mounts': mysql['Mounts'],
            'data_sha256': hashlib.sha256(mysql_dump(True)).hexdigest(),
            'schema_sha256': hashlib.sha256(mysql_dump(schema_only=True)).hexdigest()}


def protected_files():
    paths = [ROOT / '.env', ROOT / 'default.conf', ROOT / 'docker-compose.https.yml', ROOT / 'database/schema.sql']
    result = {}
    for path in paths:
        require(path.is_file(), 'Required live configuration is missing')
        result[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    # Compare certificate metadata without copying or logging private keys.
    for path in sorted((ROOT / 'certbot/conf').rglob('*')):
        if path.is_file():
            info = path.stat()
            result[str(path)] = [info.st_size, info.st_mtime_ns, path.is_symlink()]
    return result


def validate_config(config, containers):
    require(config.get('name') == PROJECT and set(config['services']) == {'backend', 'frontend', 'mysql'},
            'Unexpected production project or services; no monitoring deployment is allowed')
    front = config['services']['frontend']
    require({str(p['published']) for p in front.get('ports', [])} == {'80', '443'}, 'Existing HTTPS ports are missing')
    mounts = {v['target']: v for v in front.get('volumes', [])}
    for target, source in [('/etc/nginx/conf.d/default.conf', ROOT / 'default.conf'),
                           ('/etc/letsencrypt', ROOT / 'certbot/conf'),
                           ('/var/www/certbot', ROOT / 'certbot/www')]:
        value = mounts.get(target, {})
        require(value.get('source') == str(source) and value.get('read_only') is True, 'Existing HTTPS mount differs')
    for container in containers:
        require(container['Config']['Labels'].get('com.docker.compose.project') == PROJECT, 'Container belongs to another project')
    require(containers[2]['State'].get('Health', {}).get('Status') == 'healthy', 'MySQL is not healthy')
    actual = environment(containers[0])
    configured = config['services']['backend'].get('environment', {})
    require(all(str(configured.get(k, '')) == actual.get(k, '') for k in CRITICAL_ENV),
            'Live backend credentials/settings differ from Compose; stop before recreation')
    require(str(configured.get('APP_DEMO_SEED_ADMIN', 'false')).lower() == 'false', 'Admin bootstrap must remain disabled')
    require(not configured.get('APP_DEMO_ADMIN_PASSWORD'), 'Admin bootstrap password must remain absent')


def requested_config(config, images):
    expected = copy.deepcopy(config)
    for service, image in images.items():
        expected['services'][service]['image'] = image
    prospective = json.loads(compose('config', '--format', 'json', override={
        'services': {service: {'image': image} for service, image in images.items()}}))
    require(prospective == expected, 'Proposed Compose changes extend beyond the two app images')
    return expected


def pin_images(source, images):
    result = source
    for service, image in images.items():
        repo = 'chethannn7/banking-' + service
        pattern = re.compile(r'(?m)^([ \t]*image:[ \t]*)([\'"]?)' + re.escape(repo) +
                             r'(?::(?:[A-Za-z0-9_.-]+|\$\{IMAGE_TAG:-latest\})|@sha256:[0-9a-f]{64})\2([ \t]*(?:#.*)?)$')
        result, count = pattern.subn(lambda m: m[1] + m[2] + image + m[2] + m[3], result)
        require(count == 1, 'Cannot safely identify exactly one image pin for ' + service)
    return result


def atomic_replace(path, content):
    old = path.stat()
    fd, name = tempfile.mkstemp(prefix='.ci-compose-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            os.fchmod(output.fileno(), stat.S_IMODE(old.st_mode))
            os.fchown(output.fileno(), old.st_uid, old.st_gid)
            output.write(content); output.flush(); os.fsync(output.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def https(path='/', *, http=False):
    port, scheme = (80, 'http') if http else (443, 'https')
    output = run(['curl', '--connect-timeout', '3', '--max-time', '8', '-sS',
                  '--resolve', f'{DOMAIN}:{port}:127.0.0.1', '-w', '\n%{http_code}',
                  f'{scheme}://{DOMAIN}{path}'], timeout=10, label='Origin HTTPS check')
    body, status_code = output.rsplit(b'\n', 1)
    return int(status_code), body


def backend_up():
    health = json.loads(run(['docker', 'exec', 'banking-frontend', 'wget', '-q', '-T', '5', '-O', '-',
                             'http://backend:8080/actuator/health'], timeout=8, label='Backend health check'))
    return health.get('status') == 'UP'


def readiness(expected_ids, original_env, timeout=180):
    deadline = time.monotonic() + timeout
    count = 0; identity = None
    while time.monotonic() < deadline:
        try:
            current = inspect()
            require(all(c['State']['Running'] and not c['State']['Restarting'] for c in current[:2]), 'App is not running')
            require(all(current[i]['Image'] == expected_ids[service] for i, service in enumerate(SERVICES)), 'Wrong app image is running')
            require(all(environment(current[0]).get(k) == original_env.get(k) for k in CRITICAL_ENV), 'Runtime credentials changed')
            require(backend_up(), 'Backend is not UP')
            code, body = https()
            asset = re.search(rb'<script\b[^>]*\bsrc=["\'](/assets/[^"\'?#]+\.js)["\']', body)
            require(code == 200 and b'id="root"' in body and asset, 'HTTPS React page is unavailable')
            asset_code, asset_body = https(asset[1].decode())
            require(asset_code == 200 and asset_body.strip() and not asset_body.lstrip().lower().startswith(b'<!doctype html'),
                    'HTTPS JavaScript bundle is unavailable')
            require(https('/api/customer/account')[0] in (401, 403), 'HTTPS API proxy is not reaching authorization')
            require(https(http=True)[0] == 301, 'HTTP-to-HTTPS redirect changed')
            new_identity = [(c['Id'], c['RestartCount']) for c in current[:2]]
            count = count + 1 if new_identity == identity else 1
            identity = new_identity
            if count >= 3:
                return
        except (DeploymentStopped, ValueError, KeyError):
            count = 0; identity = None
        time.sleep(5)
    raise DeploymentStopped('App did not pass three stable HTTPS/backend/API probes within the deadline')


def main(tag, apply=False):
    require(bool(re.fullmatch(r'[0-9]+', tag)), 'A numeric Jenkins image tag is required')
    require(ROOT.is_dir() and all((ROOT / name).is_file() for name in FILES), 'Live Compose files are missing')
    containers = inspect()
    config = json.loads(compose('config', '--format', 'json'))
    validate_config(config, containers)
    protected = protected_files()
    before = database_snapshot()
    require(backend_up(), 'Backend is not healthy before deployment')
    require(https()[0] == 200 and https(http=True)[0] == 301, 'Public application is not healthy before deployment')
    require(shutil.disk_usage(ROOT).free >= 2 * 1024**3, 'Less than 2 GiB disk is available')
    available = re.search(r'^MemAvailable:\s+(\d+)', Path('/proc/meminfo').read_text(), re.M)
    require(available and int(available[1]) >= 384 * 1024, 'Less than 384 MiB available RAM; stop')
    images = {service: f'chethannn7/banking-{service}:{tag}' for service in SERVICES}
    requested_config(config, images)
    source_path = ROOT / FILES[0]
    original = source_path.read_bytes()
    pin_images(original.decode(), images)
    if not apply:
        require(database_snapshot() == before and protected_files() == protected, 'Read-only preflight baseline changed')
        print('NOVABANK_PREFLIGHT_OK: live Compose/HTTPS, credentials, MySQL and resource checks passed; no changes applied', flush=True)
        return

    os.umask(0o077)
    with (ROOT / '.ci-deploy.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DeploymentStopped('Another production deployment holds the lock') from None
        require(database_snapshot() == before and source_path.read_bytes() == original, 'Preflight baseline changed; stop')
        backup = ROOT / 'backups' / ('jenkins-' + tag + '-' + time.strftime('%Y%m%d-%H%M%S'))
        backup.mkdir(parents=True, mode=0o700, exist_ok=False)
        full_dump = mysql_dump()
        require(b'-- Dump completed on' in full_dump[-200:], 'MySQL backup completion marker is missing')
        archive = backup / 'mysql.sql.gz'
        archive.write_bytes(gzip.compress(full_dump))
        require(gzip.decompress(archive.read_bytes()) == full_dump, 'MySQL backup readback failed')
        (backup / 'mysql.sql.gz.sha256').write_text(hashlib.sha256(archive.read_bytes()).hexdigest() + '\n')
        (backup / 'docker-compose.prod.yml').write_bytes(original)
        (backup / 'baseline.json').write_text(json.dumps({'database': before, 'protected': protected,
            'images': {service: config['services'][service]['image'] for service in SERVICES}}))
        require(database_snapshot() == before, 'Data changed while creating backup; stop')
        print('NOVABANK_BACKUP_OK: readable database backup and configuration baseline saved at ' + str(backup), flush=True)
        image_ids = {}
        for service, image in list(images.items()):
            run(['docker', 'pull', image], timeout=240, label='Pull verified app image')
            info = json.loads(run(['docker', 'image', 'inspect', image], label='Image digest inspection'))[0]
            repo = 'chethannn7/banking-' + service + '@sha256:'
            digests = [digest for digest in info.get('RepoDigests', []) if digest.startswith(repo)]
            require(len(digests) == 1, 'Cannot identify a unique immutable image digest')
            images[service] = digests[0]; image_ids[service] = info['Id']
        prospective = requested_config(config, images)
        require(source_path.read_bytes() == original and database_snapshot() == before and protected_files() == protected,
                'Live data/config changed before deployment; stop')
        atomic_replace(source_path, pin_images(original.decode(), images).encode())
        require(json.loads(compose('config', '--format', 'json')) == prospective, 'Pinned Compose configuration differs from approved images')
        compose('up', '-d', '--no-build', '--no-deps', 'backend', 'frontend')
        readiness(image_ids, environment(containers[0]))
        require(database_snapshot() == before, 'Banking data changed unexpectedly; stop, do not restore automatically')
        require(protected_files() == protected, 'HTTPS/environment configuration changed unexpectedly; stop')
        require(json.loads(compose('config', '--format', 'json')) == prospective, 'Production Compose changed during verification')
        print('NOVABANK_DEPLOY_OK: app images pinned by digest; HTTPS/API healthy; MySQL data, container, volume and credentials unchanged', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--image-tag', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        main(args.image_tag, args.apply)
    except Exception as error:
        # Do not dump exceptions, subprocess stderr, SQL or environment values into SSM/Jenkins logs.
        message = str(error) if isinstance(error, DeploymentStopped) else error.__class__.__name__
        print('NOVABANK_DEPLOY_STOPPED: ' + message + '; no automatic database restore or service rollback attempted', file=sys.stderr)
        sys.exit(1)
