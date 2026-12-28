import copy
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('ec2_deploy', Path(__file__).with_name('ec2-deploy.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(module, 'ROOT', self.root).start()
        for name in ['.env', 'default.conf', 'docker-compose.https.yml', 'database/schema.sql']:
            path = self.root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text('fixture-only\n')
        (self.root / 'certbot/conf').mkdir(parents=True)
        self.source = 'services:\n  backend:\n    image: chethannn7/banking-backend:old\n  frontend:\n    image: "chethannn7/banking-frontend:old" # preserve\n'
        (self.root / 'docker-compose.prod.yml').write_text(self.source)
        self.env = dict(zip(module.CRITICAL_ENV, ['mysql', '3306', 'banking_app', 'banking_user', 'fixture-only', 'fixture-only']))
        front_volumes = [{'target': target, 'source': str(self.root / source), 'read_only': True}
                         for target, source in [('/etc/nginx/conf.d/default.conf', 'default.conf'),
                                                ('/etc/letsencrypt', 'certbot/conf'), ('/var/www/certbot', 'certbot/www')]]
        self.config = {'name': module.PROJECT, 'services': {
            'backend': {'image': 'chethannn7/banking-backend:old', 'environment': dict(self.env, APP_DEMO_SEED_ADMIN='false')},
            'frontend': {'image': 'chethannn7/banking-frontend:old', 'ports': [{'published': '80'}, {'published': '443'}], 'volumes': front_volumes},
            'mysql': {'image': 'mysql:8.4'}}}
        self.containers = [{'Config': {'Labels': {'com.docker.compose.project': module.PROJECT}, 'Env': [k+'='+v for k,v in self.env.items()]},
                            'State': {'Health': {'Status': 'healthy'}}} for _ in range(3)]

    def prepare_main(self):
        patch.object(module, 'inspect', return_value=self.containers).start()
        snapshot = patch.object(module, 'database_snapshot', return_value={'fixture': 'unchanged'}).start()
        def compose(*args, override=None):
            value = copy.deepcopy(self.config)
            if override:
                for service, item in override['services'].items(): value['services'][service].update(item)
            return json.dumps(value).encode()
        patch.object(module, 'compose', side_effect=compose).start()
        patch.object(module, 'https', side_effect=lambda *a, **k: (301 if k.get('http') else 200, b'')).start()
        patch.object(module, 'backend_up', return_value=True).start()
        patch.object(module.shutil, 'disk_usage', return_value=SimpleNamespace(free=10*1024**3)).start()
        read_text = Path.read_text
        patch.object(Path, 'read_text', lambda path, *a, **k: 'MemAvailable: 1048576 kB\n' if str(path)=='/proc/meminfo' else read_text(path,*a,**k)).start()
        run = patch.object(module, 'run').start()
        return snapshot, run

    def test_image_pin_changes_only_the_two_images(self):
        images = {s: 'chethannn7/banking-'+s+'@sha256:'+'a'*64 for s in module.SERVICES}
        result = module.pin_images(self.source, images)
        self.assertIn('"'+images['frontend']+'" # preserve', result)
        self.assertEqual(result.replace(images['frontend'], 'chethannn7/banking-frontend:old').replace(images['backend'], 'chethannn7/banking-backend:old'), self.source)

    def test_duplicate_or_missing_image_pin_stops(self):
        for source in [self.source + '    image: chethannn7/banking-backend:other\n', 'services: {}\n']:
            with self.assertRaises(module.DeploymentStopped): module.pin_images(source, {'backend': 'chethannn7/banking-backend:18'})

    def test_live_frontend_interpolation_becomes_a_permanent_image_pin(self):
        source = self.source.replace('banking-frontend:old', 'banking-frontend:${IMAGE_TAG:-latest}')
        image = 'chethannn7/banking-frontend@sha256:' + 'b'*64
        result = module.pin_images(source, {'frontend': image})
        self.assertIn('"'+image+'" # preserve', result)
        self.assertNotIn('${IMAGE_TAG', result)

    def test_tls_and_credential_configuration_passes(self):
        module.validate_config(self.config, self.containers)

    def test_missing_https_port_stops(self):
        self.config['services']['frontend']['ports'] = [{'published': '80'}]
        with self.assertRaises(module.DeploymentStopped): module.validate_config(self.config, self.containers)

    def test_credential_drift_does_not_expose_values(self):
        self.config['services']['backend']['environment']['DB_PASSWORD'] = 'PRIVATE_TEST_ONLY'
        with self.assertRaisesRegex(module.DeploymentStopped, 'differ') as error: module.validate_config(self.config, self.containers)
        self.assertNotIn('PRIVATE_TEST_ONLY', str(error.exception))

    def test_admin_bootstrap_enabled_stops(self):
        self.config['services']['backend']['environment']['APP_DEMO_SEED_ADMIN'] = 'true'
        with self.assertRaises(module.DeploymentStopped): module.validate_config(self.config, self.containers)

    def test_monitoring_service_is_rejected(self):
        self.config['services']['grafana'] = {}
        with self.assertRaises(module.DeploymentStopped): module.validate_config(self.config, self.containers)

    def test_read_only_preflight_writes_nothing_and_starts_no_service(self):
        _, run = self.prepare_main()
        before = {str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        module.main('18', apply=False)
        self.assertEqual(before, {str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        run.assert_not_called()
        self.assertFalse((self.root / 'backups').exists())

    def test_failed_backup_prevents_pull_config_update_and_restart(self):
        _, run = self.prepare_main()
        patch.object(module, 'mysql_dump', return_value=b'incomplete dump').start()
        with self.assertRaisesRegex(module.DeploymentStopped, 'backup completion'):
            module.main('18', apply=True)
        run.assert_not_called()
        self.assertEqual((self.root / 'docker-compose.prod.yml').read_text(), self.source)

    def test_changed_database_stops_before_backup_or_restart(self):
        snapshot, run = self.prepare_main()
        snapshot.side_effect = [{'fixture': 'unchanged'}, {'fixture': 'changed'}]
        with self.assertRaisesRegex(module.DeploymentStopped, 'baseline changed'):
            module.main('18', apply=True)
        run.assert_not_called()
        self.assertFalse((self.root / 'backups').exists())

    def test_atomic_save_preserves_ownership_and_permissions(self):
        file = self.root / 'docker-compose.prod.yml'; file.chmod(0o640); before = file.stat()
        module.atomic_replace(file, b'new content')
        after = file.stat()
        self.assertEqual(file.read_bytes(), b'new content')
        self.assertEqual((before.st_uid, before.st_gid, stat.S_IMODE(before.st_mode)),
                         (after.st_uid, after.st_gid, stat.S_IMODE(after.st_mode)))

    def test_invalid_tag_stops_before_any_docker_action(self):
        _, run = self.prepare_main()
        with self.assertRaises(module.DeploymentStopped): module.main('latest')
        run.assert_not_called()

    def test_unhealthy_backend_stops_before_backup_or_restart(self):
        _, run = self.prepare_main()
        patch.object(module, 'backend_up', return_value=False).start()
        with self.assertRaisesRegex(module.DeploymentStopped, 'not healthy'):
            module.main('18', apply=True)
        run.assert_not_called()
        self.assertFalse((self.root / 'backups').exists())

    def test_applying_release_changes_only_image_pins_and_restarts_only_app_services(self):
        self.prepare_main()
        protected = module.protected_files()
        calls = []
        def compose(*args, override=None):
            calls.append(args)
            if args[0] == 'up': return b''
            value = copy.deepcopy(self.config)
            source = (self.root / 'docker-compose.prod.yml').read_text()
            for service in module.SERVICES:
                match = module.re.search('chethannn7/banking-'+service+r'(?:@sha256:[a-f0-9]{64}|:[A-Za-z0-9_.-]+)', source)
                value['services'][service]['image'] = match[0]
            if override:
                for service, item in override['services'].items(): value['services'][service].update(item)
            return json.dumps(value).encode()
        def docker(args, **kwargs):
            if args[:2] == ['docker', 'pull']: return b''
            self.assertEqual(args[:3], ['docker', 'image', 'inspect'])
            service = 'backend' if 'banking-backend' in args[3] else 'frontend'
            digest = ('a' if service=='backend' else 'b')*64
            return json.dumps([{'Id':'sha256:'+digest, 'RepoDigests':['chethannn7/banking-'+service+'@sha256:'+digest]}]).encode()
        patch.object(module, 'compose', side_effect=compose).start()
        patch.object(module, 'run', side_effect=docker).start()
        patch.object(module, 'mysql_dump', return_value=b'-- fixture SQL\n-- Dump completed on fixture\n').start()
        ready = patch.object(module, 'readiness').start()
        module.main('18', apply=True)
        self.assertEqual([c for c in calls if c[0]=='up'], [('up','-d','--no-build','--no-deps','backend','frontend')])
        ready.assert_called_once()
        self.assertEqual(protected, module.protected_files())
        source = (self.root / 'docker-compose.prod.yml').read_text()
        self.assertIn('banking-backend@sha256:'+'a'*64, source)
        self.assertIn('banking-frontend@sha256:'+'b'*64, source)
        self.assertEqual(len(list((self.root / 'backups').glob('*/mysql.sql.gz'))), 1)

    def test_readiness_requires_three_stable_https_and_backend_probes(self):
        current = copy.deepcopy(self.containers)
        ids = {'backend':'sha256:a','frontend':'sha256:b'}
        for index, service in enumerate(module.SERVICES):
            current[index].update(Image=ids[service], Id=service, RestartCount=0)
            current[index]['State'].update(Running=True, Restarting=False)
        patch.object(module, 'inspect', return_value=current).start()
        backend = patch.object(module, 'backend_up', return_value=True).start()
        def https(path='/', *, http=False):
            if http: return 301,b''
            if path.endswith('.js'): return 200,b'console.log("fixture");'
            if path.startswith('/api/'): return 403,b''
            return 200,b'<div id="root"></div><script src="/assets/app.js"></script>'
        patch.object(module, 'https', side_effect=https).start()
        sleep = patch.object(module.time, 'sleep').start()
        module.readiness(ids, self.env)
        self.assertEqual(backend.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_readiness_timeout_stops_without_attempting_rollback(self):
        current = copy.deepcopy(self.containers)
        for c in current: c['State'].update(Running=False, Restarting=False)
        patch.object(module, 'inspect', return_value=current).start()
        patch.object(module.time, 'sleep').start()
        patch.object(module.time, 'monotonic', side_effect=[0,0,200]).start()
        with self.assertRaisesRegex(module.DeploymentStopped, 'stable HTTPS'):
            module.readiness({'backend':'a','frontend':'b'},self.env)


if __name__ == '__main__':
    unittest.main()
