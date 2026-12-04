"""Tests for eval/src/prepare_tasks.py: the fixed task layout, strip_agent_files, the refusals.

Run: python3 -I -B eval/tests/test_prepare_tasks.py
Builds fake task folders in a temporary folder; runs no docker or harbor command.
"""
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
PREPARE = os.path.join(SRC, "prepare_tasks.py")
sys.dont_write_bytecode = True  # -I ignores PYTHONDONTWRITEBYTECODE
sys.path.append(SRC)
import fixed_lists  # noqa: E402

INSTRUCTION = b"Fix the bug.\n"
DOCKERFILE = b"FROM swerebench/example:latest\nWORKDIR /testbed\n"
TOML = ('[task]\nname = "t"\n\n[verifier]\ntimeout_sec = 3000.0\n\n'
        '[agent]\ntimeout_sec = 3000.0\n\n[environment]\ncpus = 1\n')
# Today's output for TOML (the pre-change script adds the same three lines).
TOML_OUT = ('[task]\nname = "t"\n\n[verifier]\nnetwork_mode = "no-network"\ntimeout_sec = 3000.0\n\n'
            '[agent]\nnetwork_mode = "allowlist"\nallowed_hosts = ["api.anthropic.com"]\n'
            'timeout_sec = 3000.0\n\n[environment]\ncpus = 1\n')


def tree(folder):
    """Relative path -> bytes (None for a folder) of every entry under folder."""
    out = {}
    for root, dirs, files in os.walk(folder):
        for entry in dirs:
            out[os.path.relpath(os.path.join(root, entry), folder)] = None
        for entry in files:
            with open(os.path.join(root, entry), "rb") as handle:
                out[os.path.relpath(handle.name, folder)] = handle.read()
    return out


class PrepareTasksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.source = os.path.join(self.root, "source")
        self.out_parent = os.path.join(self.root, "outs")
        os.makedirs(self.out_parent)
        self.out = os.path.join(self.out_parent, "out")
        self.task = os.path.join(self.source, "t1")
        self.make_task()

    def write(self, rel, data):
        path = os.path.join(self.task, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)

    def make_task(self):
        self.write("instruction.md", INSTRUCTION)
        self.write("task.toml", TOML.encode())
        self.write("environment/Dockerfile", DOCKERFILE)
        self.write("solution/solve.sh", b"#!/bin/sh\necho fix\n")
        self.write("tests/test.sh", b"#!/bin/sh\nexit 0\n")
        self.write("tests/sub/config.json", b"{}\n")

    def run_prepare(self, **keys):
        listfile = os.path.join(self.root, "list.json")
        with open(listfile, "w") as handle:
            json.dump({"candidates": [{"name": "t1", "instruction_sha256":
                                       hashlib.sha256(INSTRUCTION).hexdigest()}],
                       "tasks": ["t1"], **keys}, handle)
        return subprocess.run([sys.executable, "-I", "-B", PREPARE, listfile, "tasks", self.source,
                               self.out], capture_output=True, text=True, timeout=20)

    def assert_ok(self, done):
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return tree(os.path.join(self.out, "t1"))

    def assert_refused(self, done, text):
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("prepare_tasks: refused:", done.stderr)
        self.assertIn(text, done.stderr)
        self.assertEqual(os.listdir(self.out_parent), [], "something left behind")

    def test_no_key_gives_todays_output(self):
        got = self.assert_ok(self.run_prepare())
        want = tree(self.task)
        want["task.toml"] = TOML_OUT.encode()
        self.assertEqual(got, want)

    def test_false_key_same_as_no_key(self):
        got = self.assert_ok(self.run_prepare(strip_agent_files=False))
        self.assertEqual(got["environment/Dockerfile"], DOCKERFILE)
        self.assertEqual(got["task.toml"], TOML_OUT.encode())

    def test_empty_folders_accepted(self):
        os.remove(os.path.join(self.task, "environment", "Dockerfile"))
        os.remove(os.path.join(self.task, "solution", "solve.sh"))
        for rel in ("tests/test.sh", "tests/sub/config.json"):
            os.remove(os.path.join(self.task, rel))
        os.rmdir(os.path.join(self.task, "tests", "sub"))
        self.assert_ok(self.run_prepare())

    def test_strip_appends_one_line(self):
        got = self.assert_ok(self.run_prepare(strip_agent_files=True))
        line = got["environment/Dockerfile"][len(DOCKERFILE):]
        self.assertEqual(got["environment/Dockerfile"][:len(DOCKERFILE)], DOCKERFILE)
        self.assertEqual(line.count(b"\n"), 1)
        self.assertTrue(line.startswith(b"RUN find /testbed/ ") and line.endswith(b"\n"))
        self.assertIn(b"-exec rm -rf -- {} + && ", line)
        self.assertIn(b'&& test -z "$left"\n', line)
        for agent_file in fixed_lists.AGENT_FILES:
            self.assertEqual(line.count(b" -name " + agent_file.encode() + b" "), 2)
        self.assertEqual(got["task.toml"], TOML_OUT.encode())

    def test_strip_without_trailing_newline(self):
        self.write("environment/Dockerfile", DOCKERFILE.rstrip(b"\n"))
        got = self.assert_ok(self.run_prepare(strip_agent_files=True))
        self.assertTrue(got["environment/Dockerfile"].startswith(DOCKERFILE + b"RUN find "))
        self.assertEqual(got["environment/Dockerfile"].count(b"\n"), DOCKERFILE.count(b"\n") + 1)

    def test_strip_refuses_trailing_continuation(self):
        self.write("environment/Dockerfile", DOCKERFILE + b"RUN true \\\n")
        self.assert_refused(self.run_prepare(strip_agent_files=True), "line continuation")

    def test_non_boolean_key_refused(self):
        for value in ("true", 1, 0, None, [], {}):
            with self.subTest(value=value):
                self.assert_refused(self.run_prepare(strip_agent_files=value), "not a JSON boolean")

    def test_entries_outside_layout_refused(self):
        for rel in ("docker-compose.yaml", "environment/docker-compose.yaml", "trajectory.json",
                    "environment/x.sh", "environment/sub/Dockerfile"):
            with self.subTest(rel=rel):
                self.write(rel, b"x\n")
                self.assert_refused(self.run_prepare(), "outside the fixed task layout")
                os.remove(os.path.join(self.task, rel))

    def test_wrong_type_refused(self):
        os.remove(os.path.join(self.task, "instruction.md"))
        os.makedirs(os.path.join(self.task, "instruction.md"))
        self.assert_refused(self.run_prepare(), "has the wrong type")

    def test_network_key_refused(self):
        self.write("task.toml", TOML.replace("[agent]\n", '[agent]\nnetwork_mode = "public"\n').encode())
        self.assert_refused(self.run_prepare(), "already holds a network key")

    def test_symlink_refused(self):
        for rel, target in (("tests/sub/link", "/etc/hostname"), ("environment/Dockerfile", "/etc/hostname"),
                            ("solution", self.root)):
            with self.subTest(rel=rel):
                shutil.rmtree(self.task)
                self.make_task()
                path = os.path.join(self.task, rel)
                if os.path.isdir(path):
                    shutil.rmtree(path)
                elif os.path.exists(path):
                    os.remove(path)
                os.symlink(target, path)
                self.assert_refused(self.run_prepare(), "is not a regular file or folder")


class StripLineTest(unittest.TestCase):
    """Runs the strip line's two commands with /testbed/ swapped for a temporary folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.testbed = os.path.join(self.root, "testbed")
        self.outside = os.path.join(self.root, "outside")
        os.makedirs(self.outside)
        with open(os.path.join(self.outside, "keep"), "w") as handle:
            handle.write("keep\n")
        line = self.strip_line()
        self.assertTrue(line.startswith("RUN "))
        cmd = line[len("RUN "):].replace("/testbed/", shlex.quote(self.testbed + "/"))
        self.delete, self.check = cmd.split(" && ", 1)
        self.cmd = cmd

    def strip_line(self):
        os.makedirs(os.path.join(self.root, "task", "environment"))
        listfile = os.path.join(self.root, "list.json")
        with open(os.path.join(self.root, "task", "environment", "Dockerfile"), "wb") as handle:
            handle.write(b"FROM x\n")
        for rel, data in (("instruction.md", INSTRUCTION), ("task.toml", TOML.encode())):
            with open(os.path.join(self.root, "task", rel), "wb") as handle:
                handle.write(data)
        with open(listfile, "w") as handle:
            json.dump({"candidates": [{"name": "task", "instruction_sha256":
                                       hashlib.sha256(INSTRUCTION).hexdigest()}],
                       "tasks": ["task"], "strip_agent_files": True}, handle)
        out = os.path.join(self.root, "prepared")
        done = subprocess.run([sys.executable, "-I", "-B", PREPARE, listfile, "tasks", self.root, out],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(out, "task", "environment", "Dockerfile")) as handle:
            return handle.read().splitlines()[-1]

    def plant(self, rel, folder=False):
        path = os.path.join(self.testbed, rel)
        os.makedirs(path if folder else os.path.dirname(path), exist_ok=True)
        if not folder:
            with open(path, "w") as handle:
                handle.write("x\n")

    def sh(self, cmd):
        return subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, timeout=20)

    def test_deletes_every_type_and_passes_check(self):
        for rel in ("CLAUDE.md", "CLAUDE.local.md", "a/AGENTS.md", "a/b/.mcp.json",
                    ".claude/settings.json", ".claude/CLAUDE.md", ".git/CLAUDE.md", "src/keep.py"):
            self.plant(rel)
        self.plant("c/.claude", folder=True)
        os.symlink(self.outside, os.path.join(self.testbed, "a", ".claude"))
        os.symlink(os.path.join(self.outside, "keep"), os.path.join(self.testbed, "AGENTS.md"))
        done = self.sh(self.cmd)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(tree(self.testbed)), [".git", ".git/CLAUDE.md", "a", "a/b", "c", "src",
                                                      "src/keep.py"])
        self.assertEqual(sorted(os.listdir(self.outside)), ["keep"])  # link removed, target kept

    def test_check_fails_when_a_match_is_left(self):
        self.plant("src/keep.py")
        self.assertEqual(self.sh(self.check).returncode, 0)
        self.plant("deep/er/CLAUDE.md")
        self.assertNotEqual(self.sh(self.check).returncode, 0)

    @unittest.skipIf(os.geteuid() == 0, "root ignores folder permissions")
    def test_failed_delete_fails(self):
        self.plant("locked/CLAUDE.md")
        os.chmod(os.path.join(self.testbed, "locked"), 0o555)
        self.addCleanup(os.chmod, os.path.join(self.testbed, "locked"), 0o755)
        self.assertNotEqual(self.sh(self.cmd).returncode, 0)


if __name__ == "__main__":
    unittest.main()
