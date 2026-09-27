"""Environment routing and local lifecycle tests without Docker or cluster access."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('development', ROOT / 'scripts/development.py')
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


class DevelopmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.platform = self.path / 'platform with spaces'
        (self.platform / 'templates').mkdir(parents=True)
        (self.platform / 'Makefile').touch()
        env = patch.dict(os.environ, {'SKIP_ENV': 'development',
                         'SKIP_PLATFORM_DIR': str(self.platform),
                         'SKIP_LOCAL_CLUSTER': 'skip-unit'})
        env.start()
        self.addCleanup(env.stop)
        state = patch.object(dev, 'STATE', self.path / 'state')
        state.start()
        self.addCleanup(state.stop)

    def make(self, target, mode, dry=True):
        return subprocess.run(['make', '--no-print-directory', *(['-n'] if dry else []),
                               target, 'SKIP_ENV=' + mode], cwd=ROOT,
                              text=True, capture_output=True)

    def test_productive_bootstrap_retains_server_path(self):
        result = self.make('bootstrap', 'productive')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('./bootstrap.sh', result.stdout)
        self.assertNotIn('development.py bootstrap', result.stdout)

    def test_development_routes_away_from_ssh(self):
        for target in ('bootstrap', 'kubeconfig', 'test'):
            result = self.make(target, 'development')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('scripts/development.py', result.stdout)
            self.assertNotIn('./bootstrap.sh', result.stdout)
            self.assertNotIn('scp ', result.stdout)
            self.assertNotIn('KUBECONFIG=./kubeconfig', result.stdout)

    def test_removed_test_mode_is_rejected(self):
        result = self.make('bootstrap', 'test', dry=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Ungültiger SKIP_ENV', result.stderr)

    def test_argocd_cannot_execute_in_development(self):
        # No Kubernetes command can run: the guard is a prerequisite.
        for target in ('argocd-bootstrap', 'argocd-password', 'argocd-port-forward'):
            result = self.make(target, 'development', dry=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('ArgoCD requires', result.stdout)

    def test_local_lifecycle_cannot_execute_in_productive(self):
        result = self.make('delete-local', 'productive', dry=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('requires SKIP_ENV=development', result.stdout)

    def test_render_pins_version_mount_and_context_isolation(self):
        name, platform, config = dev.settings()
        version = yaml.safe_load((ROOT / 'versions.yml').read_text())['k3s']['version']
        self.assertEqual(config['image'], 'rancher/k3s:' + version.replace('+', '-'))
        self.assertEqual(config['volumes'][0]['volume'], str(self.platform / 'templates') + ':/templates')
        self.assertFalse(config['options']['kubeconfig']['updateDefaultKubeconfig'])
        self.assertFalse(config['options']['kubeconfig']['switchCurrentContext'])
        self.assertTrue(all(p['port'].startswith('127.0.0.1:') for p in config['ports']))

    def test_existing_foreign_cluster_is_not_adopted(self):
        cluster = dev.Cluster()
        with patch.object(dev, 'run', return_value=json.dumps([{'name': 'skip-unit'}])) as run:
            with self.assertRaisesRegex(ValueError, 'ownership'):
                cluster.create()
            self.assertEqual(run.call_count, 1)

    def test_changed_configuration_is_rejected(self):
        cluster = dev.Cluster()
        dev.private_write(cluster.marker, '{}')
        with self.assertRaisesRegex(ValueError, 'configuration changed'):
            cluster.owned()

    def test_export_only_writes_private_separate_kubeconfig(self):
        cluster = dev.Cluster()
        dev.private_write(cluster.marker, json.dumps(cluster.config))
        with patch.object(dev, 'run', return_value='current-context: k3d-skip-unit\n'):
            cluster.export_config()
        self.assertEqual(cluster.kubeconfig.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(cluster.kubeconfig, ROOT / 'kubeconfig')

    def test_wrong_context_is_rejected_before_write(self):
        cluster = dev.Cluster()
        dev.private_write(cluster.marker, json.dumps(cluster.config))
        with patch.object(dev, 'run', return_value='current-context: gaming\n'):
            with self.assertRaisesRegex(ValueError, 'Unexpected'):
                cluster.export_config()
        self.assertFalse(cluster.kubeconfig.exists())

    def test_kubectl_is_always_explicit(self):
        cluster = dev.Cluster()
        with patch.object(dev, 'run') as run:
            cluster.kubectl('get', 'nodes')
        self.assertEqual(run.call_args.args[0][:5],
                         ['kubectl', '--kubeconfig', str(cluster.kubeconfig), '--context', 'k3d-skip-unit'])

    def test_litellm_without_provider_is_skipped(self):
        cluster = dev.Cluster()
        values = dict.fromkeys(['AUTHENTIK_SECRET_KEY', 'AUTHENTIK_POSTGRES_PASSWORD',
                              'AUTHENTIK_API_TOKEN', 'OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET'], 'unit')
        with patch.object(cluster, 'secret'), patch.object(cluster, 'kubectl'), patch.object(dev, 'run') as run:
            cluster.services(values)
        run.assert_not_called()

    def test_new_cluster_creation_and_ready_wait(self):
        cluster = dev.Cluster()
        calls = []
        def execute(args, **kwargs):
            calls.append(args)
            if args[1:3] == ['cluster', 'list']:
                return '[]'
            if args[1:3] == ['kubeconfig', 'get']:
                return 'current-context: k3d-skip-unit\n'
            return ''
        with patch.object(dev, 'run', side_effect=execute):
            cluster.create()
        self.assertTrue(cluster.marker.exists())
        self.assertTrue(cluster.kubeconfig.exists())
        self.assertTrue(any(c[1:3] == ['cluster', 'create'] for c in calls))
        self.assertIn('--for=condition=Ready', calls[-1])

    def test_litellm_uses_local_context_and_stdin_secrets(self):
        cluster = dev.Cluster()
        values = dict.fromkeys(['AUTHENTIK_SECRET_KEY', 'AUTHENTIK_POSTGRES_PASSWORD',
                              'AUTHENTIK_API_TOKEN', 'OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET',
                              'LITELLM_MASTER_KEY', 'MISTRAL_API_KEY'], 'unit-secret')
        with patch.object(dev, 'run', return_value='') as run:
            cluster.services(values)
        commands = [call.args[0] for call in run.call_args_list]
        helm = commands[-1]
        self.assertEqual(helm[0], 'helm')
        self.assertIn(str(cluster.kubeconfig), helm)
        self.assertIn(cluster.context, helm)
        desired = yaml.safe_load((ROOT / 'versions.yml').read_text())['development']['litellm']['chart_version']
        self.assertEqual(helm[helm.index('--version') + 1], desired)
        self.assertTrue(all('unit-secret' not in str(command) for command in commands))
        payloads = [call.kwargs.get('payload', '') or '' for call in run.call_args_list]
        self.assertTrue(any('unit-secret' in payload for payload in payloads))

    def test_k3d_lifecycle_does_not_inherit_productive_kubeconfig(self):
        with patch.dict(os.environ, {'KUBECONFIG': '/productive/config'}):
            with patch.object(dev.subprocess, 'run') as run:
                dev.run(['k3d', 'cluster', 'delete', 'skip-unit'])
        self.assertEqual(run.call_args.kwargs['env']['KUBECONFIG'],
                         str(dev.STATE / 'k3d-management.kubeconfig'))


    def test_service_settings_use_exported_root_configuration(self):
        required = ['AUTHENTIK_SECRET_KEY', 'AUTHENTIK_POSTGRES_PASSWORD',
                    'AUTHENTIK_API_TOKEN', 'OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET', 'LITELLM_MASTER_KEY']
        content = 'SKIP_ENV=development\n'
        (self.path / '.env').write_text(content)
        env = {key: 'configured-value' for key in required}
        env['MISTRAL_API_KEY'] = ''
        with patch.object(dev, 'ROOT', self.path), patch.dict(os.environ, env):
            values = dev.env_values()
        self.assertEqual(values['OIDC_CLIENT_SECRET'], 'configured-value')
        self.assertEqual(values['MISTRAL_API_KEY'], '')
        self.assertEqual((self.path / '.env').read_text(), content)
        self.assertFalse((self.path / 'deploy/local/.env').exists())

    def test_missing_root_configuration_is_not_created(self):
        with patch.object(dev, 'ROOT', self.path):
            with self.assertRaisesRegex(ValueError, 'Create .env'):
                dev.env_values()
        self.assertFalse((self.path / '.env').exists())

    def test_existing_root_configuration_requires_development_values(self):
        (self.path / '.env').write_text('SKIP_ENV=development\n')
        with patch.object(dev, 'ROOT', self.path), patch.dict(os.environ, {'AUTHENTIK_SECRET_KEY': ''}):
            with self.assertRaisesRegex(ValueError, 'AUTHENTIK_SECRET_KEY'):
                dev.env_values()


if __name__ == '__main__':
    unittest.main()
