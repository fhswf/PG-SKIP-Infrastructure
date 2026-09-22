"""Offline decision tests; run with WSL /usr/bin/python3 -m unittest discover -s tests."""
import base64
from pathlib import Path
import unittest

import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar


ROOT = Path(__file__).resolve().parents[1]
TASKS = yaml.safe_load((ROOT / 'ansible/tasks/install-k3s.yml').read_text())
FACTS = [task['ansible.builtin.set_fact'] for task in TASKS if 'ansible.builtin.set_fact' in task]
GUARDS = next(task['ansible.builtin.assert']['that'] for task in TASKS if 'ansible.builtin.assert' in task)


def evaluate(installed='', desired='v1.35.4+k3s1', params='server --disable traefik', previous=None):
    variables = {
        'k3s_binary': {'stat': {'exists': bool(installed)}},
        'k3s_version_result': {'stdout': f'k3s version {installed} (test)\ngo version go1.24'},
        'k3s_version': desired,
        'k3s_install_exec': params,
        'k3s_previous_state': {} if previous is None else {
            'content': base64.b64encode((previous + '\n').encode()).decode()},
    }
    for facts in FACTS:
        variables.update(Templar(loader=DataLoader(), variables=variables).template(facts))
    return variables


class K3sUpdateTests(unittest.TestCase):
    def test_fresh_install(self):
        self.assertTrue(evaluate()['k3s_install_required'])

    def test_legacy_install_without_marker(self):
        self.assertTrue(evaluate(installed='v1.35.4+k3s1')['k3s_install_required'])

    def test_unchanged_install_skipped(self):
        state = evaluate()['k3s_desired_state']
        self.assertFalse(evaluate(installed='v1.35.4+k3s1', previous=state)['k3s_install_required'])

    def test_changed_flags_reapplied(self):
        state = evaluate()['k3s_desired_state']
        self.assertTrue(evaluate(installed='v1.35.4+k3s1', params='server', previous=state)['k3s_install_required'])

    def test_changed_ip_reapplied(self):
        state = evaluate(params='server --tls-san 192.0.2.1')['k3s_desired_state']
        self.assertTrue(evaluate(installed='v1.35.4+k3s1', params='server --tls-san 192.0.2.2', previous=state)['k3s_install_required'])

    def test_version_mismatch_even_with_matching_marker(self):
        state = evaluate()['k3s_desired_state']
        self.assertTrue(evaluate(installed='v1.35.3+k3s1', previous=state)['k3s_install_required'])

    def test_missing_binary_even_with_matching_marker(self):
        self.assertTrue(evaluate(previous=evaluate()['k3s_desired_state'])['k3s_install_required'])

    def test_failure_after_binary_update_retried_with_old_marker(self):
        old = evaluate(desired='v1.35.3+k3s1')['k3s_desired_state']
        self.assertTrue(evaluate(installed='v1.35.4+k3s1', previous=old)['k3s_install_required'])

    def test_upgrade_guards(self):
        cases = [
            ('v1.35.3+k3s1', 'v1.35.4+k3s1', True),
            ('v1.34.5+k3s1', 'v1.35.4+k3s1', True),
            ('v1.35.4+k3s1', 'v1.35.4+k3s1', True),
            ('v1.35.4+k3s1', 'v1.35.4+k3s2', True),
            ('v1.35.4+k3s1', 'v1.35.3+k3s1', False),
            ('v1.35.4+k3s2', 'v1.35.4+k3s1', False),
            ('v1.33.5+k3s1', 'v1.35.4+k3s1', False),
            ('v1.35.4+k3s1', 'v2.35.4+k3s1', False),
        ]
        for installed, desired, allowed in cases:
            with self.subTest(installed=installed, desired=desired):
                variables = evaluate(installed=installed, desired=desired)
                templar = Templar(loader=DataLoader(), variables=variables)
                self.assertEqual(all(templar.template('{{ ' + guard + ' }}') for guard in GUARDS), allowed)


if __name__ == '__main__':
    unittest.main()
