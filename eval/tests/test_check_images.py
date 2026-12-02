"""Tests for eval/src/check_images.py: the agentfiles classification.

Run: python3 -I -B eval/tests/test_check_images.py
A fake docker binary runs the script check_images.py sends to the container with bash on the
host, with every absolute path moved under a temporary root; a fake leak_check.sh answers
CLEAN. No real docker command, image or network is used.
"""
import os
import subprocess
import sys
import tempfile
import unittest

CHECK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "check_images.py")
sys.dont_write_bytecode = True  # -I ignores PYTHONDONTWRITEBYTECODE
IMAGE = "swerebench/sweb.eval.x86_64.example:latest"
FAKE_DOCKER = f"""#!{sys.executable} -I
import os, subprocess, sys
args = sys.argv[1:]
if args[:2] == ["image", "inspect"]:
    sys.exit(0)
if args[:1] != ["run"] or "--network none" not in " ".join(args) or args[-2] != "-c":
    sys.exit(3)
mode = os.environ["FAKE_MODE"]
if mode == "fail":
    sys.exit(1)
if mode == "garbage":
    print("not a count")
    sys.exit(0)
script = args[-1].replace(" /", " " + os.environ["FAKE_ROOT"] + "/")
sys.exit(subprocess.run(["bash", "-c", script]).returncode)
"""


class AgentFilesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        self.fs = os.path.join(self.tmp, "fs")  # stands in for the container's /
        self.testbed = os.path.join(self.fs, "testbed")
        os.makedirs(os.path.join(self.testbed, "src"))
        os.makedirs(os.path.join(self.testbed, ".git"))
        # Pruned with .git, so it never counts.
        open(os.path.join(self.testbed, ".git", "CLAUDE.md"), "w").close()
        os.makedirs(os.path.join(self.fs, "root"))
        os.makedirs(os.path.join(self.fs, "etc"))
        task = os.path.join(self.tmp, "tasks", "t1", "environment")
        os.makedirs(task)
        with open(os.path.join(task, "Dockerfile"), "w") as handle:
            handle.write(f"FROM {IMAGE}\n")
        for folder in ("oracle", "nop"):
            os.makedirs(os.path.join(self.tmp, folder))
        self.docker = self.script("docker", FAKE_DOCKER)
        # check_images.py calls eval/scripts/leak_check.sh relative to its working folder.
        self.script(os.path.join("eval", "scripts", "leak_check.sh"), "#!/bin/sh\nexit 0\n")

    def script(self, rel, text):
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        os.chmod(path, 0o700)
        return path

    def agentfiles(self, mode="run"):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "FAKE_ROOT": self.fs,
               "FAKE_MODE": mode}
        proc = subprocess.run(
            [sys.executable, "-I", "-B", CHECK, "tasks", "oracle", "nop", "check.log",
             self.docker], cwd=self.tmp, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        lines = proc.stdout.splitlines()
        self.assertEqual(len(lines), 1, proc.stdout)
        prefix = "RESULT t1 oracle=none nop=none leak=CLEAN agentfiles="
        self.assertTrue(lines[0].startswith(prefix), lines[0])
        return lines[0][len(prefix):]

    def test_outside(self):
        for rel in ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude", "root/.claude",
                    "etc/claude-code"):
            with self.subTest(path=rel):
                path = os.path.join(self.fs, rel)
                os.symlink("/nonexistent", path)  # a dangling symlink still counts
                self.assertEqual(self.agentfiles(), "outside")
                os.unlink(path)
        # Outside wins over a /testbed match.
        os.makedirs(os.path.join(self.fs, "etc", "claude-code"))
        open(os.path.join(self.testbed, "src", "AGENTS.md"), "w").close()
        self.assertEqual(self.agentfiles(), "outside")

    def test_present(self):
        # A .claude symlink in /testbed counts (every type matches).
        os.symlink("/nonexistent", os.path.join(self.testbed, "src", ".claude"))
        self.assertEqual(self.agentfiles(), "present")

    def test_none(self):
        self.assertEqual(self.agentfiles(), "none")

    def test_error(self):
        for mode in ("fail", "garbage"):
            with self.subTest(mode=mode):
                self.assertEqual(self.agentfiles(mode), "error")
        os.rename(self.testbed, self.testbed + ".gone")  # the real find fails
        self.assertEqual(self.agentfiles(), "error")


if __name__ == "__main__":
    unittest.main()
