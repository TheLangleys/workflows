#!/usr/bin/env python3
"""Runs homelab-apt-collect against stub ssh and ansible commands."""

import json
import os
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "bin" / "homelab-apt-collect"
STUBS = {
    "ansible": '#!/bin/sh\necho "  hosts (2):"\nprintf "    a.internal\\n    b.internal\\n"\n',
    "ansible-inventory": """#!/bin/sh
echo '{"_meta":{"hostvars":{"a.internal":{"ansible_user":"agent"},"b.internal":{"ansible_user":"agent"}}}}'
""",
    # Answers with $FIXTURES/<host>.json, or fails as an unreachable host does
    "ssh": """#!/bin/sh
for arg; do case $arg in agent@*) host=${arg#agent@};; esac; done
cat >/dev/null
cat "$FIXTURES/$host.json" 2>/dev/null || { echo "connect to host $host: timed out" >&2; exit 255; }
""",
}


def update(package, version, archive="resolute-updates"):
    return {"package": package, "architecture": "amd64", "installed_version": "1", "candidate_version": version,
            "source_package": package, "download_bytes": 1, "origins": [{"origin": "Ubuntu", "archive": archive}]}


class Collect(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        for name, text in STUBS.items():
            path = self.root / "bin" / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)

    def answer(self, host, *updates):
        (self.root / f"{host}.json").write_text(json.dumps({
            "os": {"id": "ubuntu", "version": "26.04", "codename": "resolute"},
            "reboot_required": False, "updates": updates}))

    def run_script(self):
        return subprocess.run([SCRIPT], capture_output=True, text=True, env={
            **os.environ, "PATH": f"{self.root}/bin:{os.environ['PATH']}", "FIXTURES": str(self.root),
            "HOMELAB_APT_REPO": str(self.root), "HOMELAB_APT_STATE": str(self.root / "state")})

    def snapshots(self, host):
        return sorted((self.root / "state" / host).glob("*.json"))

    def test_first_run_lists_everything_as_new(self):
        self.answer("a.internal", update("curl", "2", "resolute-security"), update("vim", "2"))
        self.answer("b.internal")
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("a.internal: 2 updates (1 security), 2 new, 0 changed", result.stdout)
        self.assertIn("b.internal: 0 updates", result.stdout)

    def test_changes_since_the_previous_snapshot(self):
        self.answer("a.internal", update("curl", "2"), update("vim", "2"), update("jq", "2"))
        self.answer("b.internal")
        self.run_script()
        first = self.snapshots("a.internal")[0]
        first.rename(first.with_name("2026-01-01T00:00:00Z.json"))
        # Newer than the good one, so they are met first and skipped
        first.with_name("2026-01-02T00:00:00Z.json").write_text("{")
        first.with_name("2026-01-03T00:00:00Z.json").symlink_to("missing")
        # vim has the same candidate, but another version was installed since
        self.answer("a.internal", update("curl", "3"), {**update("vim", "2"), "installed_version": "1.5"},
                    update("git", "2"))
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        latest = json.loads(self.snapshots("a.internal")[-1].read_text())
        self.assertEqual(latest["previous_snapshot"], "2026-01-01T00:00:00Z.json")
        self.assertEqual([u["package"] for u in latest["changes"]["new"]], ["git"])
        self.assertEqual([c["current"]["package"] for c in latest["changes"]["changed"]], ["curl", "vim"])
        self.assertEqual([u["package"] for u in latest["changes"]["no_longer_listed"]], ["jq"])

    def test_a_failed_host_fails_the_run_and_keeps_the_others(self):
        self.answer("a.internal", update("curl", "2"))
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("b.internal: FAILED: connect to host b.internal: timed out", result.stderr)
        self.assertEqual(len(self.snapshots("a.internal")), 1)
        self.assertFalse((self.root / "state" / "b.internal").exists())


if __name__ == "__main__":
    unittest.main()
