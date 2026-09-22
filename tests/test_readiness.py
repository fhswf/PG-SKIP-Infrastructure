"""Run the real Ansible readiness tasks locally against a simulated k3s CLI."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TASKS = Path(__file__).resolve().parents[1] / 'ansible/tasks/check-readiness.yml'
FAKE = '''#!/usr/bin/python3
import os, sys
args = sys.argv[1:]
with open(os.environ['CALL_LOG'], 'a') as log:
    log.write(' '.join(args) + '\\n')
if args[:3] == ['kubectl', 'get', 'nodes']:
    print('node/test-node' if 'name' in args else 'test-node ' + ('Ready' if os.environ['SCENARIO'] == 'ready' else 'NotReady'))
elif args[:2] == ['kubectl', 'wait']:
    if os.environ['SCENARIO'] == 'ready':
        print('node/test-node condition met')
    else:
        print('error: timed out waiting for the condition on nodes/test-node', file=sys.stderr)
        sys.exit(1)
else:
    sys.exit('Unexpected command: ' + repr(args))
'''


class ReadinessTests(unittest.TestCase):
    def run_play(self, scenario, check=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cli = root/'k3s'
            cli.write_text(FAKE)
            cli.chmod(0o755)
            log = root/'calls.log'
            play = root/'play.json'
            play.write_text(json.dumps([{
                'hosts': 'localhost', 'connection': 'local', 'gather_facts': False,
                'environment': {'PATH': str(root) + ':' + os.environ['PATH'],
                                'SCENARIO': scenario, 'CALL_LOG': str(log)},
                'tasks': [{'ansible.builtin.import_tasks': str(TASKS)}],
            }]))
            cmd = ['ansible-playbook', '-i', 'localhost,', str(play)]
            if check:
                cmd.append('--check')
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            return result, log.read_text() if log.exists() else ''

    def test_ready_succeeds_and_reports_status(self):
        result, calls = self.run_play('ready')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('test-node Ready', result.stdout)
        self.assertIn('--for=condition=Ready nodes --all --timeout=300s', calls)
        self.assertNotIn('Bootstrap wegen fehlender', result.stdout)

    def test_timeout_fails_even_when_status_query_succeeds(self):
        result, calls = self.run_play('timeout')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('Bootstrap ist nicht erfolgreich', result.stdout)
        self.assertIn('test-node NotReady', result.stdout)
        self.assertIn('timed out', result.stdout)
        self.assertIn('--request-timeout=10s', calls)

    def test_check_mode_does_not_contact_cluster(self):
        result, calls = self.run_play('timeout', check=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(calls, '')


if __name__ == '__main__':
    unittest.main()
