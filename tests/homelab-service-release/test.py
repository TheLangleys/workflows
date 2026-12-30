#!/usr/bin/env python3
"""Run homelab-service-release and its shared sub-DAGs with stub commands."""

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

DAG = pathlib.Path(__file__).resolve().parents[2] / "dags/homelab-service-release.yml"
SHARED_DAGS = pathlib.Path("/workflows/main/sub-dags")
THREAD_ID = "mcp:fixture-thread"
SIGNER = "fixture-operator"

STUB = """#!/usr/bin/env python3
import json
import os
import pathlib
import sys

name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
root = pathlib.Path(os.environ["FIXTURE_ROOT"])
with (root / "calls.jsonl").open("a") as log:
    print(json.dumps([name, *args]), file=log)

if name == "t3-thread-bot":
    if args == ["check", "TheLangleys"]:
        assert os.environ["DAG_NAME"] == "homelab-service-release"
        if os.environ["BOT_FAILURE"] == "check":
            sys.exit("no token for the workflow")
        if os.environ["BOT_FAILURE"] == "invalid":
            sys.exit("the token is not valid")
        print("SIGNED_BY=fixture-operator")
    elif args == ["mcp:fixture-thread", "codex"]:
        if os.environ["BOT_FAILURE"] == "register":
            sys.exit("could not pass the token on to the thread")
    else:
        sys.exit(f"unexpected bot command: {args}")
elif name == "t3-thread-start":
    (root / "prompt").write_text(sys.stdin.read())
    print("THREAD_ID=mcp:fixture-thread")
elif name == "t3-thread-wait":
    assert args == ["--result", "mcp:fixture-thread"]
    assert os.environ["T3_THREAD_WAIT_TIMEOUT"] == "7200"
    result = root / "result.json"
    result.write_text(json.dumps({"status": "opened", "pull_requests": [{"repository": "TheLangleys/homelab"}]}))
    print(f"RESULT_FILE={result}")
"""


class ServiceRelease(unittest.TestCase):
    def test_yaml_has_no_legacy_operator_settings(self):
        parsed = subprocess.check_output(["yq", "-o=json", ".", DAG], text=True)
        self.assertIsInstance(json.loads(parsed)["steps"], list)
        self.assertNotRegex(parsed, r"\b(COMMIT_AS|THREAD_OPERATOR)\b")

    def run_dag(self, failure=""):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = pathlib.Path(temp.name)
        dags = root / "dags"
        stubs = root / "bin"
        dags.mkdir()
        stubs.mkdir()
        shutil.copyfile(DAG, dags / DAG.name)
        for name in ("artifact-wait", "t3-thread-start", "t3-thread-wait"):
            shutil.copyfile(SHARED_DAGS / f"{name}.yml", dags / f"{name}.yml")
        for name in ("artifact-wait", "t3-thread-bot", "t3-thread-start", "t3-thread-wait", "notify-send"):
            path = stubs / name
            path.write_text(STUB)
            path.chmod(0o755)

        base = root / "base.yml"
        base.write_text(json.dumps({"env": [
            {"PATH": f"{stubs}:/usr/bin:/bin"},
            {"FIXTURE_ROOT": str(root)},
            {"BOT_FAILURE": failure},
        ]}))
        config = root / "config.yml"
        config.write_text(json.dumps({
            "skip_examples": True,
            "auth": {"mode": "none"},
            "paths": {"dags_dir": str(dags), "alt_dags_dir": str(dags), "base_config": str(base)},
        }))
        result = subprocess.run([
            "dagu", "start", "--dagu-home", root / "dagu", "--config", config,
            "--run-id", "fixture-run", dags / DAG.name, "--",
            "TAG=gelato@0.3.1", "SERVICE=Gelato", "IMAGE=example.invalid/gelato",
            "URL=https://example.invalid/releases/0.3.1",
        ], cwd=root, env={"PATH": os.environ["PATH"], "HOME": str(root)},
            capture_output=True, text=True, timeout=30)
        diagnostic = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1 if failure else 0, diagnostic)
        log = root / "calls.jsonl"
        self.assertTrue(log.is_file(), diagnostic)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return root, calls, diagnostic

    def test_checks_token_then_registers_and_waits_for_the_started_thread(self):
        root, calls, _ = self.run_dag()
        self.assertEqual(calls[:2], [
            ["t3-thread-bot", "check", "TheLangleys"],
            ["artifact-wait", "oci:example.invalid/gelato:0.3.1"],
        ])
        self.assertEqual(calls[2][0], "t3-thread-start")
        self.assertIn("--provider", calls[2])
        self.assertEqual(calls[2][calls[2].index("--provider") + 1], "codex")
        self.assertNotIn("--operator", calls[2])
        self.assertEqual(calls[3:], [
            ["t3-thread-bot", THREAD_ID, "codex"],
            ["t3-thread-wait", "--result", THREAD_ID],
        ])
        prompt = (root / "prompt").read_text()
        self.assertIn(f"Name {SIGNER} as the operator who signed", prompt)
        self.assertIn("contact that operator if you need help", prompt)
        self.assertNotIn("${SIGNED_BY}", prompt)
        self.assertIn("`git operator bot` up to 12 times, waiting 10 seconds between attempts", prompt)
        self.assertIn("report `failed` without committing or pushing", prompt)
        self.assertIn("`watch_pull_request` and `until` set to `checks`", prompt)
        self.assertIn("wait for homelab's Apply run of the merge commit to finish", prompt)
        self.assertIn("`RESULT:`", prompt)

    def test_missing_or_invalid_token_stops_before_image_wait_and_launch(self):
        for failure, error in [("check", "no token for the workflow"), ("invalid", "the token is not valid")]:
            with self.subTest(failure=failure):
                _, calls, output = self.run_dag(failure)
                self.assertIn(error, output)
                self.assertEqual([args[0] for args in calls], ["t3-thread-bot", "notify-send"])
                self.assertEqual(calls[0], ["t3-thread-bot", "check", "TheLangleys"])

    def test_registration_failure_stops_before_thread_wait(self):
        _, calls, output = self.run_dag("register")
        self.assertIn("could not pass the token on to the thread", output)
        self.assertEqual([args[0] for args in calls], [
            "t3-thread-bot", "artifact-wait", "t3-thread-start", "t3-thread-bot", "notify-send",
        ])
        self.assertEqual(calls[3], ["t3-thread-bot", THREAD_ID, "codex"])


if __name__ == "__main__":
    unittest.main()
