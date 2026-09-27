#!/usr/bin/env python3
"""Local infrastructure lifecycle. Never uses the default Kubernetes context."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import yaml

# Also supports import-based offline tests.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from versions import development_chart_version

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / 'deploy/local'
STATE = ROOT / '.local'


def run(args, capture=False, payload=None):
    env = os.environ.copy()
    if args[0] == 'k3d':
        # Lifecycle commands may otherwise clean up the user's default kubeconfig.
        STATE.mkdir(parents=True, exist_ok=True)
        env['KUBECONFIG'] = str(STATE / 'k3d-management.kubeconfig')
    return subprocess.run(args, check=True, text=True, input=payload,
                          env=env, stdout=subprocess.PIPE if capture else None).stdout


def settings():
    name = os.environ.get('SKIP_LOCAL_CLUSTER', 'skip-development')
    if not re.fullmatch(r'skip-[a-z0-9][a-z0-9-]{0,35}', name):
        raise ValueError('SKIP_LOCAL_CLUSTER must start with skip- and use lowercase letters, digits and hyphens.')
    platform = Path(os.environ.get('SKIP_PLATFORM_DIR', '../PG-SKIP-Platform')).expanduser().resolve()
    if not (platform / 'templates').is_dir() or not (platform / 'Makefile').is_file():
        raise ValueError('SKIP_PLATFORM_DIR must point to the Platform repository with templates/ and Makefile.')
    version = yaml.safe_load((ROOT / 'versions.yml').read_text())['k3s']['version']
    if not re.fullmatch(r'v\d+\.\d+\.\d+\+k3s\d+', version):
        raise ValueError('Invalid k3s version in versions.yml')
    config = yaml.safe_load((LOCAL / 'k3d-cluster.yaml').read_text())
    config['metadata']['name'] = name
    config['image'] = 'rancher/k3s:' + version.replace('+', '-')
    config['volumes'][0]['volume'] = str(platform / 'templates') + ':/templates'
    return name, platform, config


def require_tools(*names):
    missing = [name for name in names if not shutil.which(name)]
    if missing:
        raise ValueError('Missing tools in WSL/Linux: ' + ', '.join(missing))


def private_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.chmod(path, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(content)


def env_values():
    # Make loads the single root .env and exports its values, including explicit
    # command-line overrides. Do not parse it a second time with different rules.
    if not (ROOT / '.env').is_file():
        raise ValueError('Create .env from .env.example in the repository root first.')
    required = ['AUTHENTIK_SECRET_KEY', 'AUTHENTIK_POSTGRES_PASSWORD',
                'AUTHENTIK_API_TOKEN', 'OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET', 'LITELLM_MASTER_KEY']
    values = {key: os.environ.get(key, '') for key in required + ['MISTRAL_API_KEY']}
    for key in required:
        if not values[key]:
            raise ValueError('Missing ' + key + ' in root .env; add the Development settings from .env.example and run via make.')
    return values


class Cluster:
    def __init__(self):
        self.name, self.platform, self.config = settings()
        self.context = 'k3d-' + self.name
        self.kubeconfig = STATE / (self.name + '.kubeconfig')
        self.marker = STATE / (self.name + '.json')

    def owned(self):
        if not self.marker.exists():
            raise ValueError('No local ownership record; run make bootstrap first. Existing clusters are not adopted.')
        record = json.loads(self.marker.read_text())
        if record != self.config:
            raise ValueError('Local cluster configuration changed. Restore the original settings, delete the old local cluster, then bootstrap again.')

    def export_config(self):
        self.owned()
        content = run(['k3d', 'kubeconfig', 'get', self.name], capture=True)
        data = yaml.safe_load(content)
        if data.get('current-context') != self.context:
            raise ValueError('Unexpected local Kubernetes context.')
        private_write(self.kubeconfig, content)

    def kubectl(self, *args, payload=None, capture=False):
        return run(['kubectl', '--kubeconfig', str(self.kubeconfig), '--context', self.context,
                    *args], payload=payload, capture=capture)

    def apply(self, document):
        self.kubectl('apply', '-f', '-', payload=json.dumps(document))

    def secret(self, namespace, name, values):
        self.apply({'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': namespace}})
        self.apply({'apiVersion': 'v1', 'kind': 'Secret', 'type': 'Opaque',
                    'metadata': {'name': name, 'namespace': namespace}, 'stringData': values})

    def create(self):
        existing = json.loads(run(['k3d', 'cluster', 'list', '-o', 'json'], capture=True))
        if any(cluster['name'] == self.name for cluster in existing):
            self.owned()
            run(['k3d', 'cluster', 'start', self.name])
        else:
            STATE.mkdir(exist_ok=True)
            config_path = STATE / (self.name + '.yaml')
            private_write(config_path, yaml.safe_dump(self.config))
            # Record before creation so a partial failed creation can be retried/deleted.
            private_write(self.marker, json.dumps(self.config))
            run(['k3d', 'cluster', 'create', '--config', str(config_path)])
        self.export_config()
        self.kubectl('wait', '--for=condition=Ready', 'nodes', '--all', '--timeout=300s')

    def services(self, values):
        self.secret('authentik', 'authentik-env', {key: values[key] for key in (
            'AUTHENTIK_SECRET_KEY', 'AUTHENTIK_POSTGRES_PASSWORD', 'AUTHENTIK_API_TOKEN',
            'OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET')})
        self.kubectl('apply', '-k', str(LOCAL / 'dependencies/authentik'))
        for resource in ('statefulset/authentik-postgres', 'deployment/authentik-redis',
                         'deployment/authentik-server', 'deployment/authentik-worker'):
            self.kubectl('-n', 'authentik', 'rollout', 'status', resource, '--timeout=600s')
        if values.get('MISTRAL_API_KEY'):
            self.secret('litellm', 'litellm-env', {'PROXY_MASTER_KEY': values['LITELLM_MASTER_KEY'],
                                                'MISTRAL_API_KEY': values['MISTRAL_API_KEY']})
            version = development_chart_version(yaml.safe_load((ROOT / 'versions.yml').read_text()))
            run(['helm', '--kubeconfig', str(self.kubeconfig), '--kube-context', self.context,
                 'upgrade', '--install', 'litellm', 'oci://ghcr.io/berriai/litellm-helm',
                 '--version', version, '--namespace', 'litellm',
                 '-f', str(LOCAL / 'dependencies/litellm/values.yaml'), '--wait', '--timeout', '10m'])
        else:
            print('LiteLLM skipped: MISTRAL_API_KEY is empty. Existing LiteLLM installations are retained.')

    def handoff(self):
        print('Local infrastructure ready. Platform stays in its own repository.')
        print('KUBECONFIG=' + str(self.kubeconfig))
        print('Context: ' + self.context)
        print('Next: follow deploy/local/README.md to run Platform bootstrap and make dev.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['bootstrap', 'preflight', 'render', 'kubeconfig',
                                          'start', 'stop', 'delete', 'status', 'services'])
    args = parser.parse_args()
    try:
        if os.environ.get('SKIP_ENV') != 'development':
            raise ValueError('Local commands require SKIP_ENV=development.')
        cluster = Cluster()
        if args.action == 'render':
            print(yaml.safe_dump(cluster.config), end='')
            return 0
        require_tools('docker', 'k3d', 'kubectl', *(['helm'] if args.action in ('bootstrap', 'preflight', 'services') else []))
        # Refuse remote Docker endpoints: this lifecycle is explicitly local.
        endpoint = json.loads(run(['docker', 'context', 'inspect'], capture=True))[0]['Endpoints']['docker']['Host']
        if os.environ.get('DOCKER_HOST', endpoint).startswith(('tcp:', 'ssh:')):
            raise ValueError('A local Docker engine is required; remote Docker endpoints are not supported.')
        run(['docker', 'info'], capture=True)
        if args.action == 'preflight':
            print('Tools, Docker and Platform path are available.')
        elif args.action == 'bootstrap':
            values = env_values()
            cluster.create()
            cluster.services(values)
            cluster.handoff()
        else:
            cluster.owned()
            if args.action in ('start', 'stop', 'delete'):
                run(['k3d', 'cluster', args.action, cluster.name])
                if args.action == 'delete':
                    cluster.kubeconfig.unlink(missing_ok=True)
                    cluster.marker.unlink()
                elif args.action == 'start':
                    cluster.export_config()
                    cluster.kubectl('wait', '--for=condition=Ready', 'nodes', '--all', '--timeout=300s')
            else:
                cluster.export_config()
                if args.action == 'services':
                    cluster.services(env_values())
                elif args.action == 'status':
                    cluster.kubectl('get', 'nodes')
                    cluster.kubectl('get', 'pods', '-A')
                else:
                    cluster.handoff()
        return 0
    except (ValueError, OSError, KeyError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        print('Local setup failed: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
