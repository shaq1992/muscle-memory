"""Tests for the plugin manifests, .claude-plugin/plugin.json and
.claude-plugin/marketplace.json.

The repo is installable as the Claude Code plugin `mm` from the marketplace
`muscle-memory`, which lives in this same repo with `source: "."`. Plugin
users receive a release only when the plugin.json `version` string changes
(docs: plugins/host-marketplace.md "Release a new version"), so the plugin
version is kept equal to the VERSION file, verbatim. These tests pin:

1. plugin.json parses and names the plugin `mm` (a wrong name moves every
   command under a different /<prefix>:);
2. plugin.json `version` equals VERSION (a release that bumps one without
   the other would leave plugin users on the old copy, silently);
3. marketplace.json parses, is named `muscle-memory`, and lists exactly one
   plugin `mm` sourced from the repo root;
4. the marketplace entry carries no `version` of its own (plugin.json wins
   silently, so a second copy could only drift);
5. `claude plugin validate --strict` passes on a copy of the shippable tree
   (what git publishes, without local-only excluded files) and on the
   marketplace manifest -- skipped where the `claude` CLI is not installed
   (the tests-only GitHub Action has none).

Stdlib-only (unittest); pytest collects these classes natively.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DIR = HARNESS_ROOT / ".claude-plugin"
PLUGIN_JSON = PLUGIN_DIR / "plugin.json"
MARKETPLACE_JSON = PLUGIN_DIR / "marketplace.json"
VERSION_FILE = HARNESS_ROOT / "VERSION"


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


class PluginManifestTest(unittest.TestCase):
    def test_plugin_manifest_parses_and_is_named_mm(self):
        self.assertEqual(_load(PLUGIN_JSON).get("name"), "mm")

    def test_plugin_version_matches_VERSION(self):
        version = VERSION_FILE.read_text(encoding="utf-8").strip()
        self.assertEqual(
            _load(PLUGIN_JSON).get("version"),
            version,
            "plugin.json version must equal VERSION: plugin users only "
            "receive a release when the plugin version string changes",
        )


class MarketplaceManifestTest(unittest.TestCase):
    def test_marketplace_manifest_parses_and_lists_mm_from_repo_root(self):
        market = _load(MARKETPLACE_JSON)
        self.assertEqual(market.get("name"), "muscle-memory")
        plugins = market.get("plugins")
        self.assertIsInstance(plugins, list)
        self.assertEqual(len(plugins), 1)
        self.assertEqual(plugins[0].get("name"), "mm")
        self.assertEqual(plugins[0].get("source"), ".")

    def test_marketplace_entry_carries_no_version(self):
        for entry in _load(MARKETPLACE_JSON).get("plugins", []):
            self.assertNotIn(
                "version",
                entry,
                "keep the version in plugin.json only; a second copy drifts",
            )


def _copy_shippable_tree(dest):
    """Copy the files git would publish (tracked, plus untracked files that
    are not ignored) into dest. Validating the working tree directly would
    also see local-only files kept out through .git/info/exclude (a
    maintainer's CLAUDE.md, docs/), which never reach a plugin user."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=HARNESS_ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    for rel in filter(None, listed.split("\0")):
        src = HARNESS_ROOT / rel
        if not src.is_file():  # deleted in the working tree
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


@unittest.skipIf(shutil.which("claude") is None, "claude CLI not on PATH")
class ClaudePluginValidateTest(unittest.TestCase):
    def _validate(self, target, cwd):
        return subprocess.run(
            ["claude", "plugin", "validate", "--strict", str(target)],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def test_claude_plugin_validate_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            _copy_shippable_tree(root)
            self._assert_valid(root)

    def _assert_valid(self, root):
        for target in (root, root / ".claude-plugin" / "marketplace.json"):
            with self.subTest(target=str(target.relative_to(root.parent))):
                result = self._validate(target, root)
                self.assertEqual(
                    result.returncode,
                    0,
                    f"validate --strict failed on {target}:\n"
                    f"{result.stdout}\n{result.stderr}",
                )


if __name__ == "__main__":
    unittest.main()
