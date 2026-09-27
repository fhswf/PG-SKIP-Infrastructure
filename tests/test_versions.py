"""Offline tests of version propagation; no cluster or network access."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

MODULE = Path(__file__).resolve().parents[1] / "scripts/versions.py"
spec = importlib.util.spec_from_file_location("versions", MODULE)
versions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(versions)


class VersionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.patch = patch.object(versions, "ROOT", self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        (self.root / "apps").mkdir()
        self.manifest = self.root / "apps/chart.yaml"
        self.source = 'kind: HelmChart\nspec:\n  version: "1.0.0" # keep comment\n  valuesContent: |-\n    password: leave-unchanged\n'
        self.manifest.write_text(self.source)
        self.data = {"schema_version": 1, "k3s": {"version": "v1.35.4+k3s1"},
                     "argocd": {"version": "v3.5.2"},
                     "new_service": {"manifest": "apps/chart.yaml", "chart_version": "2.0.0"}}

    def test_new_chart_preserves_other_content_and_is_idempotent(self):
        changes = versions.planned_changes(self.data)
        self.assertEqual(changes[self.manifest], self.source.replace('"1.0.0"', '"2.0.0"'))
        self.manifest.write_text(changes[self.manifest])
        self.assertEqual(versions.planned_changes(self.data), {})

    def test_image_update_selects_named_container(self):
        self.manifest.write_text("kind: Deployment\nspec:\n  template:\n    spec:\n      containers:\n        - name: sidecar\n          image: sidecar:v1.0.0\n        - name: service\n          image: service:latest\n")
        self.data["new_service"] = {"manifest": "apps/chart.yaml", "container": "service",
                                    "image": "service@sha256:" + "a" * 64}
        result = yaml.safe_load(versions.planned_changes(self.data)[self.manifest])
        containers = result["spec"]["template"]["spec"]["containers"]
        self.assertEqual(containers[0]["image"], "sidecar:v1.0.0")
        self.assertEqual(containers[1]["image"], self.data["new_service"]["image"])

    def test_floating_image_rejected(self):
        self.data["new_service"] = {"manifest": "apps/chart.yaml", "container": "service", "image": "service:latest"}
        with self.assertRaisesRegex(ValueError, "release tag"):
            versions.planned_changes(self.data)
        self.assertEqual(self.manifest.read_text(), self.source)

    def test_invalid_later_target_does_not_write_earlier_change(self):
        self.data["bad"] = {"manifest": "../outside.yaml", "chart_version": "1.0.0"}
        with self.assertRaisesRegex(ValueError, "inside apps"):
            versions.planned_changes(self.data)
        self.assertEqual(self.manifest.read_text(), self.source)

    def test_check_reports_drift_and_sync_resolves_it(self):
        (self.root / "versions.yml").write_text(yaml.safe_dump(self.data))
        with patch("sys.argv", ["versions.py", "check"]):
            self.assertEqual(versions.main(), 1)
        with patch("sys.argv", ["versions.py", "sync"]):
            self.assertEqual(versions.main(), 0)
        with patch("sys.argv", ["versions.py", "check"]):
            self.assertEqual(versions.main(), 0)


    def test_development_version_is_validated_without_manifest_changes(self):
        self.data["development"] = {"litellm": {"chart_version": "1.101.0"}}
        changes = versions.planned_changes(self.data)
        self.assertEqual(set(changes), {self.manifest})
        self.assertEqual(versions.development_chart_version(self.data), "1.101.0")

    def test_invalid_development_versions_rejected(self):
        for value in ("latest", "", 123, "1.2", None):
            with self.subTest(value=value):
                self.data["development"] = {"litellm": {"chart_version": value}}
                (self.root / "versions.yml").write_text(yaml.safe_dump(self.data))
                with self.assertRaisesRegex(ValueError, "concrete version"):
                    versions.load_versions()
                with self.assertRaises(ValueError):
                    versions.planned_changes(self.data)

    def test_malformed_development_configuration_rejected(self):
        for entry in (None, {}, {"litellm": {}}, {"litellm": {"chart_verison": "1.2.3"}}):
            with self.subTest(entry=entry):
                self.data["development"] = entry
                with self.assertRaises(ValueError):
                    versions.planned_changes(self.data)


if __name__ == "__main__":
    unittest.main()
