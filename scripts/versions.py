#!/usr/bin/env python3
"""Read central versions and synchronize selected YAML scalars without reformatting."""
import argparse
import json
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]


def scalar_at(node, path):
    for part in path:
        if isinstance(part, int) and isinstance(node, yaml.SequenceNode):
            node = node.value[part]
        elif isinstance(node, yaml.MappingNode):
            matches = [value for key, value in node.value if key.value == part]
            if len(matches) != 1:
                raise ValueError(f"Missing or duplicate YAML field: {part}")
            node = matches[0]
        else:
            raise ValueError(f"Invalid YAML path: {path}")
    if not isinstance(node, yaml.ScalarNode):
        raise ValueError(f"Expected scalar at {path}")
    return node


def pinned_image(value):
    if not isinstance(value, str) or re.search(r"\s", value):
        return False
    if "@" in value:
        return bool(re.fullmatch(r"[^@]+@sha256:[0-9a-f]{64}", value))
    tag = value.rsplit("/", 1)[-1]
    return ":" in tag and bool(re.fullmatch(r"v?\d+\.\d+\.\d+[A-Za-z0-9_.-]*|RELEASE\.\d{4}-\d{2}-\d{2}T[0-9TZ-]+", tag.split(":", 1)[1]))



def development_chart_version(data):
    development = data.get("development")
    if not isinstance(development, dict) or set(development) != {"litellm"}:
        raise ValueError("development must contain the litellm version configuration")
    entry = development["litellm"]
    if not isinstance(entry, dict) or set(entry) != {"chart_version"}:
        raise ValueError("development.litellm requires chart_version")
    value = entry["chart_version"]
    if not isinstance(value, str) or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?", value):
        raise ValueError("development.litellm.chart_version must be a concrete version")
    return value


def load_versions():
    data = yaml.safe_load((ROOT / "versions.yml").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("versions.yml requires schema_version: 1")
    for name, pattern in (("k3s", r"v\d+\.\d+\.\d+\+k3s\d+"),
                          ("argocd", r"v\d+\.\d+\.\d+")):
        value = data.get(name, {}).get("version")
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise ValueError(f"{name}.version must be a concrete release version")
    if "development" in data:
        development_chart_version(data)
    return data


def planned_changes(data):
    if "development" in data:
        development_chart_version(data)
    changes = {}
    managed = set()
    for name, entry in data.items():
        if name in ("schema_version", "k3s", "argocd", "development"):
            continue
        if not isinstance(entry, dict) or "manifest" not in entry:
            raise ValueError(f"{name}: manifest is required")
        path = (ROOT / entry["manifest"]).resolve()
        if not path.is_relative_to((ROOT / "apps").resolve()):
            raise ValueError(f"{name}: manifest must be inside apps/")
        source = changes.get(path, path.read_text(encoding="utf-8"))
        document = yaml.safe_load(source)
        if not isinstance(document, dict):
            raise ValueError(f"{name}: expected one Kubernetes manifest")
        if "chart_version" in entry and "image" not in entry:
            desired = entry["chart_version"]
            if not isinstance(desired, str) or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?", desired):
                raise ValueError(f"{name}: chart_version must be a concrete version")
            if document.get("kind") != "HelmChart":
                raise ValueError(f"{name}: expected HelmChart")
            field = ["spec", "version"]
        elif "image" in entry and "chart_version" not in entry:
            desired = entry["image"]
            if not pinned_image(desired):
                raise ValueError(f"{name}: image must use a release tag or sha256 digest")
            containers = document["spec"]["template"]["spec"]["containers"]
            indices = [i for i, container in enumerate(containers)
                       if container["name"] == entry.get("container")]
            if len(indices) != 1:
                raise ValueError(f"{name}: container must identify exactly one container")
            field = ["spec", "template", "spec", "containers", indices[0], "image"]
        else:
            raise ValueError(f"{name}: specify exactly one of chart_version or image")
        identity = (path, tuple(field))
        if identity in managed:
            raise ValueError(f"{name}: duplicate manifest field")
        managed.add(identity)
        node = scalar_at(yaml.compose(source), field)
        if node.value != desired:
            source = source[:node.start_mark.index] + json.dumps(desired) + source[node.end_mark.index:]
        changes[path] = source
    return {path: content for path, content in changes.items()
            if path.read_text(encoding="utf-8") != content}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["sync", "check", "argocd-url"])
    args = parser.parse_args()
    try:
        data = load_versions()
        if args.command == "argocd-url":
            print(f"https://raw.githubusercontent.com/argoproj/argo-cd/{data['argocd']['version']}/manifests/install.yaml")
            return 0
        changes = planned_changes(data)
        if args.command == "check":
            for path in changes:
                print(f"Version mismatch: {path.relative_to(ROOT)}", file=sys.stderr)
            if changes:
                print("Run make versions-sync and commit the updated manifests.", file=sys.stderr)
                return 1
            print("Versions and manifests match.")
        else:
            # Validate all targets before writing any file.
            for path, content in changes.items():
                path.write_text(content, encoding="utf-8")
                print(f"Updated {path.relative_to(ROOT)}")
            if not changes:
                print("Versions and manifests already match.")
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, yaml.YAMLError) as exc:
        print(f"Version configuration error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
