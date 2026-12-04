"""Tests for eval/src/report.py: token-file refusal, the anomaly scan, the records refusal,
and the resume/archive modes (prune, complete, config, archive).

Run: python3 -I -B eval/tests/test_report.py
The token is a fake made at run time; the real token file is never read. The resume/archive
tests run a copy of report.py in a temp tree, so the real eval/.runs and eval/results are
never touched.
"""
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
REPORT = os.path.join(SRC, "report.py")
PREFIX = "sk-ant-oat"


def write_token(path, value, mode=0o600):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(value + "\n")
    os.chmod(path, mode)


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.token = PREFIX + secrets.token_urlsafe(30)
        self.token_file = os.path.join(self.tmp, "token")
        write_token(self.token_file, self.token)
        self.job = os.path.join(self.tmp, "job")
        os.makedirs(os.path.join(self.job, "trial-1"))
        with open(os.path.join(self.job, "trial-1", "result.json"), "w") as handle:
            handle.write("{}")

    def run_report(self, *args, token_file=None):
        return subprocess.run(
            [sys.executable, "-I", "-B", REPORT, args[0], self.job, token_file or self.token_file,
             *args[1:]], capture_output=True, text=True, timeout=10)

    def assert_refused(self, done):
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("token file refused", done.stderr)
        self.assertNotIn(self.token, done.stdout + done.stderr)

    def test_symlinked_token_refused(self):
        link = os.path.join(self.tmp, "link")
        os.symlink(self.token_file, link)
        self.assert_refused(self.run_report("scan", token_file=link))

    def test_fifo_token_refused_without_hanging(self):
        fifo = os.path.join(self.tmp, "fifo")
        os.mkfifo(fifo, 0o600)
        self.assert_refused(self.run_report("scan", token_file=fifo))

    def test_token_mode_644_refused(self):
        loose = os.path.join(self.tmp, "loose")
        write_token(loose, self.token, 0o644)
        self.assert_refused(self.run_report("scan", token_file=loose))

    def test_scan_clean_folder(self):
        done = self.run_report("scan")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("anomaly scan: 0 found", done.stdout)

    def test_scan_fifo_in_folder(self):
        os.mkfifo(os.path.join(self.job, "trial-1", "pipe"))
        done = self.run_report("scan")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertIn("not a regular file or folder", done.stdout)

    def test_records_written(self):
        done = self.run_report("records", "job-r1", "plain", "1.00")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.job, "records.jsonl")))

    def test_records_token_like_text_exits_3(self):
        # The token holds a fixed record key (17 characters), so every record holds token text.
        os.unlink(self.token_file)
        write_token(self.token_file, PREFIX + "rate_limit_events" + secrets.token_urlsafe(15))
        done = self.run_report("records", "job-r1", "plain", "1.00")
        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertIn("records: not written (token-like text in a record)", done.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.job, "records.jsonl")))

    def test_records_round_up_to_99(self):
        for job, expected in (("cmp1-plain-r12", 12), ("cmp1-plain-r1", 1), ("cmp1-plain-r100", None)):
            records = os.path.join(self.job, "records.jsonl")
            if os.path.exists(records):
                os.unlink(records)
            done = self.run_report("records", job, "plain", "1.00")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            with open(records) as handle:
                self.assertEqual(json.loads(handle.readline())["round"], expected, job)


AGENT = "conclave_agent:ConclaveClaudeCode"
MODEL = "claude-opus-5-5"
TASKS = ("task-a", "task-b", "task-c")
LIMIT_TEXT = "You've hit your limit · resets 3am"
RUN_KEYS = {"job", "arm", "round", "list", "model", "cli", "plugin_version", "commit",
            "fleet_version", "budget", "started", "archived", "trials", "reruns", "pruned"}


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(data if isinstance(data, str) else json.dumps(data, indent=2))


def digest(path):
    """Every entry under path: 'dir', 'link', or the sha256 of the file."""
    out = {}
    for top, dirs, files in os.walk(path):
        for entry in dirs + files:
            full = os.path.join(top, entry)
            rel = os.path.relpath(full, path)
            if os.path.islink(full):
                out[rel] = "link"
            elif os.path.isdir(full):
                out[rel] = "dir"
            else:
                with open(full, "rb") as handle:
                    out[rel] = hashlib.sha256(handle.read()).hexdigest()
    return out


class ResumeTest(unittest.TestCase):
    """prune, complete, config, archive on a copy of report.py in <tmp>/repo/eval/src."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.repo = os.path.join(self.root, "repo")
        src = os.path.join(self.repo, "eval", "src")
        os.makedirs(src)
        for fname in ("report.py", "fixed_lists.py"):
            shutil.copy(os.path.join(SRC, fname), src)
        self.report = os.path.join(src, "report.py")
        for folder in (".runs/jobs", ".runs/meta", "results"):
            os.makedirs(os.path.join(self.repo, "eval", folder))
        self.results = os.path.join(self.repo, "eval", "results")
        self.tasks_rel = "eval/.runs/tasks/fx3"
        for task in TASKS:
            os.makedirs(os.path.join(self.repo, self.tasks_rel, task))
        self.token = PREFIX + secrets.token_urlsafe(30)
        self.token_file = os.path.join(self.root, "token")
        write_token(self.token_file, self.token)
        self.job = "cmp1-fleet-r12"
        self.job_rel = f"eval/.runs/jobs/{self.job}"
        self.job_dir = os.path.join(self.repo, self.job_rel)
        os.makedirs(self.job_dir)
        self.plugin_src = os.path.join(self.repo, "eval", ".runs", "export", "abc1234")
        self.config = {
            "job_name": self.job, "n_attempts": 1,
            "environment": {"type": "docker", "mounts": None, "extra_docker_compose": []},
            "verifier": {"override_timeout_sec": None, "disable": False},
            "agents": [{"name": AGENT, "import_path": None, "model_name": MODEL,
                        "kwargs": {"version": "2.1.327", "max_budget_usd": "2.00",
                                   "plugin_src": self.plugin_src},
                        "mcp_servers": [], "skills": []}],
            "datasets": [{"path": self.tasks_rel, "task_names": None,
                          "exclude_task_names": None, "n_tasks": None}],
        }
        self.meta = {
            "job": self.job, "arm": "fleet", "round": 12, "filter": None, "list": "fx3",
            "tasks_dir": self.tasks_rel, "model": MODEL, "budget": 2.0, "skill_prefix": None,
            "cli": "2.1.327", "plugin_version": "0.3.0", "commit": "abc1234",
            "fleet_version": "abc1234", "started": "2026-12-02T09:00:00Z", "reruns": {},
            "pruned": [], "last_exit": 5, "config_sha256": None,
        }
        self.meta_rel = f"eval/.runs/meta/{self.job}.json"
        self.meta_path = os.path.join(self.repo, self.meta_rel)
        self.write_config()
        for task in TASKS:
            self.trial(task)
        write_json(os.path.join(self.job_dir, "records.jsonl"),
                   "".join(json.dumps({"task": t, "round": 12}) + "\n" for t in TASKS))

    def write_config(self):
        """The job config.json, with its sha256 recorded in the meta file."""
        path = os.path.join(self.job_dir, "config.json")
        write_json(path, self.config)
        with open(path, "rb") as handle:
            self.meta["config_sha256"] = hashlib.sha256(handle.read()).hexdigest()
        self.write_meta()

    def write_meta(self):
        write_json(self.meta_path, self.meta)

    def trial(self, task, trial=None, exc=None, finished=True, final=None, result=True):
        trial = trial or f"{task}__abc"
        tdir = os.path.join(self.job_dir, trial)
        os.makedirs(os.path.join(tdir, "agent-host"))
        write_json(os.path.join(tdir, "config.json"),
                   {"task": {"path": f"{self.tasks_rel}/{task}"}, "trial_name": trial})
        if result is True:
            write_json(os.path.join(tdir, "result.json"), {
                "finished_at": "2026-12-02T10:00:00Z" if finished else None,
                "exception_info": {"exception_type": exc, "exception_message": "m",
                                   "exception_traceback": "t",
                                   "occurred_at": "2026-12-02T10:00:00Z"} if exc else None,
                "verifier_result": {"rewards": {"reward": 1}}})
        elif result is not None:
            write_json(os.path.join(tdir, "result.json"), result)
        final = final or {"type": "result", "subtype": "success", "is_error": False, "result": "done"}
        write_json(os.path.join(tdir, "agent-host", "claude-code.txt"), json.dumps(final) + "\n")
        return trial

    def run_mode(self, mode, *args, job_rel=None):
        return subprocess.run(
            [sys.executable, "-I", "-B", self.report, mode, job_rel or self.job_rel,
             self.token_file, *args], capture_output=True, text=True, timeout=20, cwd=self.repo)

    def run_config(self, model=MODEL, plugin_src=None):
        return self.run_mode("config", self.meta_rel, AGENT, model, plugin_src or self.plugin_src)

    def cut(self, task="task-c"):
        shutil.rmtree(os.path.join(self.job_dir, f"{task}__abc"))
        self.trial(task, exc="ApiUsageLimitError")

    # --- prune ---

    def test_prune_deletes_only_interrupted_trials(self):
        limit = {"type": "result", "subtype": "success", "is_error": True, "result": LIMIT_TEXT}
        cut = {
            self.trial("t-noresult", result=None): "no-result",
            self.trial("t-notdict", result="[]"): "no-result",
            self.trial("t-unfinished", finished=False): "unfinished",
            self.trial("t-cancelled", exc="CancelledError"): "cancelled",
            self.trial("t-usage", exc="ApiUsageLimitError"): "usage-limit",
            self.trial("t-rate", exc="ApiRateLimitError"): "rate-limit",
            self.trial("t-limit", exc="NonZeroAgentExitCodeError", final=limit): "limit-text",
        }
        kept = [f"{t}__abc" for t in TASKS] + [
            self.trial("t-forged", final=limit),
            self.trial("t-forged-other", exc="AgentTimeoutError", final=limit),
            self.trial("t-nonzero", exc="NonZeroAgentExitCodeError",
                       final={"type": "result", "is_error": True, "result": "boom"}),
        ]
        before = {t: digest(os.path.join(self.job_dir, t)) for t in kept}
        with open(os.path.join(self.job_dir, "config.json"), "rb") as handle:
            config_bytes = handle.read()
        done = self.run_mode("prune", self.meta_rel)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        printed = {line for line in done.stdout.splitlines() if line.startswith("pruned ")}
        self.assertEqual(printed, {f"pruned {t}: {label}" for t, label in cut.items()})
        trial_dirs = {e for e in os.listdir(self.job_dir) if os.path.isdir(os.path.join(self.job_dir, e))}
        self.assertEqual(trial_dirs, set(kept))
        for t in kept:
            self.assertEqual(digest(os.path.join(self.job_dir, t)), before[t], t)
        with open(os.path.join(self.job_dir, "config.json"), "rb") as handle:
            self.assertEqual(handle.read(), config_bytes)
        self.assertFalse(os.path.exists(os.path.join(self.job_dir, "records.jsonl")))
        with open(self.meta_path) as handle:
            meta = json.load(handle)
        tasks = {t: t.split("__")[0] for t in cut}
        self.assertEqual(meta["reruns"], {task: 1 for task in tasks.values()})
        self.assertEqual(sorted(map(json.dumps, meta["pruned"])), sorted(
            json.dumps({"task": tasks[t], "label": label}) for t, label in cut.items()))
        others = lambda m: {k: v for k, v in m.items() if k not in ("reruns", "pruned")}
        self.assertEqual(others(meta), others(self.meta))
        self.assertEqual(list(meta), list(self.meta))
        self.assertEqual([e for e in os.listdir(os.path.dirname(self.meta_path))],
                         [os.path.basename(self.meta_path)])

    def test_prune_accumulates_reruns(self):
        self.meta["reruns"] = {"task-c": 2}
        self.meta["pruned"] = [{"task": "task-c", "label": "usage-limit"}] * 2
        self.write_meta()
        self.cut()
        done = self.run_mode("prune", self.meta_rel)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        with open(self.meta_path) as handle:
            meta = json.load(handle)
        self.assertEqual(meta["reruns"], {"task-c": 3})
        self.assertEqual(len(meta["pruned"]), 3)

    def assert_prune_refused(self, job_rel=None):
        job_dir = os.path.join(self.repo, job_rel or self.job_rel)
        before = digest(job_dir)
        with open(self.meta_path, "rb") as handle:
            meta_bytes = handle.read()
        done = self.run_mode("prune", self.meta_rel, job_rel=job_rel)
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertNotIn("pruned ", done.stdout)
        self.assertEqual(digest(job_dir), before)
        with open(self.meta_path, "rb") as handle:
            self.assertEqual(handle.read(), meta_bytes)
        return done

    def test_prune_refuses_symlinked_child(self):
        self.cut()
        os.symlink(self.root, os.path.join(self.job_dir, "escape"))
        self.assert_prune_refused()

    def test_prune_refuses_job_outside_jobs_folder(self):
        self.cut()
        other = f"eval/.runs/other/{self.job}"
        shutil.copytree(self.job_dir, os.path.join(self.repo, other))
        self.assert_prune_refused(other)

    def test_prune_refuses_symlinked_job_folder(self):
        self.cut()
        moved = os.path.join(self.root, self.job)
        os.rename(self.job_dir, moved)
        os.symlink(moved, self.job_dir)
        before = digest(moved)
        done = self.run_mode("prune", self.meta_rel)
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)
        self.assertEqual(digest(moved), before)

    def test_prune_refuses_trial_name_mismatch(self):
        self.cut()
        write_json(os.path.join(self.job_dir, "task-a__abc", "config.json"),
                   {"task": {"path": f"{self.tasks_rel}/task-a"}, "trial_name": "other"})
        self.assert_prune_refused()

    def test_prune_refuses_fourth_rerun(self):
        self.meta["reruns"] = {"task-c": 3}
        self.write_meta()
        self.cut()
        self.assertIn("more than 3 times", self.assert_prune_refused().stdout)

    def test_prune_refuses_job_config_naming_another_job(self):
        self.cut()
        self.config["job_name"] = "other"
        self.write_config()
        self.assert_prune_refused()

    def test_prune_refuses_bad_meta(self):
        self.cut()
        self.meta["commit"] = "not-a-sha"
        self.write_meta()
        self.assertIn("commit", self.assert_prune_refused().stdout)

    # --- complete ---

    def test_complete(self):
        done = self.run_mode("complete", self.tasks_rel)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("complete: 3/3", done.stdout)

    def test_incomplete_missing_interrupted_duplicate(self):
        shutil.rmtree(os.path.join(self.job_dir, "task-a__abc"))
        self.cut("task-b")
        self.trial("task-c", trial="task-c__def")
        done = self.run_mode("complete", self.tasks_rel)
        self.assertEqual(done.returncode, 5, done.stdout + done.stderr)
        self.assertIn("incomplete: 1 missing, 1 interrupted, 1 duplicate", done.stdout)

    def test_complete_refuses_symlinked_tasks_folder(self):
        os.symlink(os.path.join(self.repo, self.tasks_rel), os.path.join(self.repo, "eval", "link"))
        done = self.run_mode("complete", "eval/link")
        self.assertEqual(done.returncode, 4, done.stdout + done.stderr)

    # --- config ---

    def test_config_matches(self):
        done = self.run_config()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.config["datasets"][0]["path"] = os.path.join(self.repo, self.tasks_rel)
        self.write_config()
        self.assertEqual(self.run_config().returncode, 0)

    def test_config_plain_arm(self):
        self.meta["arm"] = "plain"
        del self.config["agents"][0]["kwargs"]["plugin_src"]
        self.write_config()
        self.assertEqual(self.run_config(plugin_src="-").returncode, 0)
        self.assertEqual(self.run_config().returncode, 2)

    def assert_config_refused(self, label, done=None):
        self.write_config()
        done = done or self.run_config()
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn(label, done.stdout)

    def test_config_refusals(self):
        def agent(**changes):
            return lambda c: c["agents"][0].update(changes)
        cases = (
            (agent(model_name="claude-sonnet-5-5"), "model"),
            (agent(name=None, import_path="evil:Agent"), "agent import path"),
            (lambda c: c["agents"][0]["kwargs"].update(effort="high"), "agent kwargs keys"),
            (lambda c: c["agents"][0]["kwargs"].update(max_budget_usd="9.00"), "agent kwargs values"),
            (lambda c: c["agents"][0]["kwargs"].update(version="2.1.1"), "agent kwargs values"),
            (agent(env={"X": "1"}), "env"),
            (lambda c: c["environment"].update(env={"X": "1"}), "env"),
            (lambda c: c["verifier"].update(env={"X": "1"}), "env"),
            (lambda c: c["environment"].update(mounts=[{"source": "/", "target": "/h"}]), "mounts"),
            (lambda c: c["environment"].update(extra_docker_compose=["x.yml"]), "mounts"),
            (lambda c: c["datasets"][0].update(path=self.root), "dataset path"),
            (lambda c: c["datasets"][0].update(task_names=["task-a"]), "task filter"),
            (lambda c: c["verifier"].update(disable=True), "verification disabled"),
            (lambda c: c.update(n_attempts=2), "n_attempts"),
            (lambda c: c["agents"].append(dict(c["agents"][0])), "one agent and one dataset"),
        )
        original = json.dumps(self.config)
        for change, label in cases:
            with self.subTest(label=label):
                self.config = json.loads(original)
                change(self.config)
                self.assert_config_refused(label)

    def test_config_refuses_wrong_plugin_src_and_model_argument(self):
        self.write_config()
        self.assert_config_refused("agent kwargs values", self.run_config(plugin_src=self.root))
        self.assert_config_refused("model", self.run_config(model="claude-sonnet-5-5"))

    def test_config_refuses_tampered_file(self):
        with open(os.path.join(self.job_dir, "config.json"), "a") as handle:
            handle.write(" ")
        done = self.run_config()
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("sha256", done.stdout)
        self.meta["config_sha256"] = None
        self.write_meta()
        self.assertEqual(self.run_config().returncode, 2)

    # --- archive ---

    def dest(self):
        return os.path.join(self.results, "fx3", "opus-5-5__cli-2.1.327__fleet-0.3.0", "runs", self.job)

    def test_archive(self):
        self.meta["reruns"] = {"task-c": 1}
        self.meta["pruned"] = [{"task": "task-c", "label": "limit-text"}]
        self.write_meta()
        done = self.run_mode("archive", self.meta_rel)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(sorted(os.listdir(self.dest())), ["records.jsonl", "run.json"])
        with open(os.path.join(self.job_dir, "records.jsonl"), "rb") as a, \
                open(os.path.join(self.dest(), "records.jsonl"), "rb") as b:
            self.assertEqual(a.read(), b.read())
        with open(os.path.join(self.dest(), "run.json")) as handle:
            run = json.load(handle)
        self.assertEqual(set(run), RUN_KEYS)
        self.assertNotIn(self.repo, json.dumps(run))
        self.assertEqual((run["round"], run["trials"], run["budget"], run["reruns"], run["pruned"]),
                         (12, 3, 2.0, {"task-c": 1}, [{"task": "task-c", "label": "limit-text"}]))
        self.assertRegex(run["archived"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
        before = digest(self.results)
        again = self.run_mode("archive", self.meta_rel)
        self.assertEqual(again.returncode, 2, again.stdout + again.stderr)
        self.assertEqual(digest(self.results), before)

    def assert_archive_refused(self, code):
        done = self.run_mode("archive", self.meta_rel)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done

    def test_archive_refuses_symlinked_ancestor(self):
        elsewhere = os.path.join(self.root, "elsewhere")
        os.mkdir(elsewhere)
        os.symlink(elsewhere, os.path.join(self.results, "fx3"))
        self.assert_archive_refused(4)
        self.assertEqual(os.listdir(elsewhere), [])

    def test_archive_refuses_bad_fields(self):
        original = dict(self.meta)
        for key, value in (("plugin_version", "0.3"), ("started", "2026-12-02 09:00"),
                           ("round", 3), ("round", None), ("model", "other"),
                           ("pruned", [{"task": "task-c", "label": "made-up"}]),
                           ("reruns", {"task-c": 4}), ("list", "../x")):
            with self.subTest(key=key, value=value):
                self.meta = dict(original, **{key: value})
                self.write_meta()
                self.assert_archive_refused(4)
                self.assertEqual(os.listdir(self.results), [])

    def test_archive_token_like_text_leaves_nothing(self):
        with open(os.path.join(self.job_dir, "records.jsonl"), "a") as handle:
            handle.write(json.dumps({"note": self.token[4:20]}) + "\n")
        done = self.assert_archive_refused(3)
        self.assertNotIn(self.token[4:20], done.stdout + done.stderr)
        self.assertEqual(os.listdir(self.results), [])

    def test_new_modes_refuse_wrong_arguments(self):
        for mode in ("prune", "complete", "config", "archive"):
            self.assertEqual(self.run_mode(mode).returncode, 2, mode)


if __name__ == "__main__":
    unittest.main()
