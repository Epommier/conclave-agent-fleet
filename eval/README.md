# Eval harness

This folder compares a plain Claude Code session with the same session run through `/conclave:implement`. Both arms work on real SWE-rebench tasks, each in its own container, driven by the Harbor runner (`harbor==0.26.0`). The output is a report with resolve rates, cost, time and tokens per arm. It is not a pass or fail verdict.

## Why

The fleet plans, dispatches subagents and verifies, so it spends more per task than a plain session. The eval measures whether it resolves more tasks, and at what cost and time.

Both arms get the same tasks, the same model, the same Claude Code version (`run_arm.sh` pins `2.1.327`) and the same task container. Only the agent setup differs.

## How it works

```mermaid
flowchart LR
  D[Dataset] --> C[Free checks]
  C --> L[Task list]
  L --> P[Prepared tasks]
  P --> A1[Plain arm]
  P --> A2[Fleet arm]
  A1 --> R[records.jsonl]
  A2 --> R
  R --> S[summary.py]
```

### The two arms

| Arm | Agent class | What it adds |
|---|---|---|
| `plain` | `conclave_agent:GuardedClaudeCode` | The runner's Claude Code agent, plus a host-only copy of the agent log folder. |
| `fleet` | `conclave_agent:ConclaveClaudeCode` | Everything in `plain`, plus the plugin, the host channel flags, two hooks and the `/conclave:implement ` prefix. |

- Host-only copy: the agent log folder is mounted into the container and written by root there. Before the runner's post-run step reads it, `GuardedClaudeCode` copies it to a sibling folder `agent-host/` without following symlinks. Only regular files and folders are copied, at most 200 MB per file and 500 MB in total. Skipped entries are listed in `agent-host/ANOMALIES.txt`. Every later host-side read uses the copy.
- Plugin: `run_arm.sh fleet` exports `.claude-plugin`, `agents`, `skills`, `guidance`, `hooks`, `eval/hooks/approver.py` and `eval/hooks/redirect_plans.py` as committed at `HEAD` (`git archive`) into `eval/.runs/export/<short-sha>`. It refuses to run if those paths have uncommitted changes. The agent uploads the export to `/opt/conclave` in the container.
- Flags: `--input-format stream-json`, `--permission-prompt-tool stdio` and `--plugin-dir /opt/conclave`. Without the host channel, `-p` does not offer the question tool.
- Prefix: the task text is sent as `/conclave:implement <task>`. A task that is only a path or a URL is refused, because the skill would read or fetch it.
- Report program: `eval/src/report.py` (trial-folder scan, summary and records, called by `run_arm.sh`). Image checks: `eval/src/check_images.py` (called by `check_tasks.sh`).
- Both arms run with `--permission-mode=bypassPermissions` (the runner's default, checked in `test_conclave_agent.py`).
- Agent guard: `GuardedClaudeCode.setup` (both arms) counts, as root, the agent files left under `/testbed/` before the runner installs the CLI. It refuses to start when the count fails, when its output is not a single integer, or when it is above 0. It deletes nothing.

### Unattended gates

The fleet arm installs two `PreToolUse` hooks:

- `approver.py` (matcher `AskUserQuestion`): answers each question with the option marked "(recommended)", or the first option, and logs each answer to `approver.jsonl`. Any error blocks the call (exit 2).
- `redirect_plans.py` (matcher `Write|Edit|Read`): Claude Code refuses writes under any `.claude` folder in unattended runs, so a call on `~/.claude/plans/<name>.md` is rewritten to the per-run folder `/logs/agent/plans/<name>.md` and logged to `redirect.jsonl`. Any other call passes untouched.

Both hooks check `CONCLAVE_EVAL=1`. Without it, `approver.py` prints an error and exits 2, which blocks the call, and `redirect_plans.py` does nothing and exits 0.

### Tasks

- Dataset: `swe-rebench/swe-rebench-leaderboard` (860 task definitions). Downloaded 2026-11-18 for the first list and 2026-12-01 for the second (ref `latest`, no digest printed).
- Task lists. Each holds the candidates with the sha256 of each instruction, the excluded tasks with a reason, the free-check results and the final `tasks`.
  - `tasklists/2026-05-v1.json`: May 2026, 8 tasks.
  - `tasklists/2026-03-to-05-v1.json`: March to May 2026, 99 tasks, with `"strip_agent_files": true`.
- Rule of `2026-05-v1`, in plain words: take every task created in May 2026; drop tasks whose text fails a text screen; drop tasks whose reference fix does not grade 1 or whose do-nothing run does not grade 0, both with the restricted network; drop tasks whose image fails the structural leak check; drop tasks whose repository holds agent-instruction or agent-config files.
- Rule of `2026-03-to-05-v1`, in plain words: take every task whose `created_at` (in `tests/config.json`) is from March to May 2026; drop tasks excluded by the text screens (a model-free scan plus a model screen); drop tasks whose reference fix does not grade 1 or whose do-nothing run does not grade 0, with the restricted network; drop tasks whose image fails the structural leak check or whose agent-file check gives `outside` or `error`. Agent files inside `/testbed` no longer exclude a task: they are deleted when the image is built.
- File allowlist: `prepare_tasks.py` refuses a task that holds anything besides `instruction.md`, `task.toml`, `environment/Dockerfile`, and files and folders under `solution/` and `tests/`. Each entry must be a regular file or a folder.
- Agent-file stripping: with the list key `"strip_agent_files": true` (absent means false), `prepare_tasks.py` appends one `RUN` line to each copy's `environment/Dockerfile`. The line deletes every entry under `/testbed/` named `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` or `.claude`, of any type (a symlink is deleted as a link), skipping `.git`. It then fails the build if any match is left. The runner builds that Dockerfile for every trial, so the files are gone before the CLI is installed, for the reference fix, the do-nothing run and both arms alike. The names come from `AGENT_FILES` in `fixed_lists.py`.
- Stripping residual: the content stays in `/testbed/.git`. The deleted files show in `git status`, and a `git checkout -- .` restores them. After that, agent files in subfolders may load.
- Two tasks need the network to grade, so both lists exclude them. In diagnostic copies, the reference fix graded 0 with grading offline (also with the agent phase on the public network) and 1 with grading on the public network. `olofk__fusesoc-776_interface`: `test_export` downloads a GitHub archive. `geopython__pygeoapi-2338`: a test fetches a remote resource. Grading stays offline.

### Network

`prepare_tasks.py` copies each listed task and adds a network policy to its `task.toml`:

- agent phase: `network_mode = "allowlist"`, `allowed_hosts = ["api.anthropic.com"]`;
- verifier phase: `network_mode = "no-network"`, so grading runs offline.

The tasks folder passed to `run_arm.sh` therefore selects the agent-phase network.

### Records

After each job, `run_arm.sh` writes one record per trial to `eval/.runs/jobs/<job>/records.jsonl`. It does so only when the token search is clean and the anomaly scan found nothing. A record holds only numbers, booleans, null, and strings from fixed lists or strict patterns (task and trial names, model, exception type, CLI version, fleet commit). It holds no free text from the container. A record that contains 12 characters in a row of the token, forwards or reversed, stops the write.

### Summary

`summary.py` reads the job folders and validates every record again with the writer's rules. Invalid records, and tasks with more than one record in a job, are dropped and counted.

- Job folders must be named `cmp1-<plain|fleet>-r<1-99>`.
- Only complete rounds are compared: a round counts when both arms have one valid record for every listed task.
- Fleet trials whose question calls differ from their approver lines are approver errors, left out of the resolve rates.
- Mean per-task difference (fleet minus plain) with an interval from 10000 bootstrap resamples of tasks, seed 20261120, 2.5th and 97.5th percentiles.
- Agent times above 3000 seconds (the tasks' agent limit) are wall-clock artefacts and set aside from the time figures.
- Spend counts a trial without a cost, or a missing record, at its arm's cap plus 1.00. The caps are fixed in the file: plain 1.00, fleet 2.50.
- Output: `records.jsonl`, `meta.json` and `summary.md` in the out-dir.

### Files

| File | Purpose |
|---|---|
| `eval/scripts/run_arm.sh` | Runs one arm, then the token search, anomaly scan, summary and records. |
| `eval/scripts/check_tasks.sh` | Free checks on task copies: reference fix, do-nothing run, leak check, agent files. No token, no model. |
| `eval/scripts/smoke.sh` | One unattended `/conclave:implement` run on a throwaway repository, on the host. Spends money. |
| `eval/scripts/leak_check.sh` | Looks for the reference fix hidden inside a task image. |
| `eval/src/conclave_agent.py` | The two agent classes for the runner. |
| `eval/src/report.py` | Checks, summarises and records one job folder; called by `run_arm.sh`. |
| `eval/src/summary.py` | Compares the arms from their records. |
| `eval/src/prepare_tasks.py` | Builds task copies with the restricted network from a task list; checks the file allowlist and, when the list asks, appends the strip line. |
| `eval/src/fixed_lists.py` | Fixed validation lists and patterns shared by `report.py` and `summary.py`. |
| `eval/src/check_images.py` | Checks each task image: oracle and nop rewards, leak verdict, agent files; called by `check_tasks.sh`. |
| `eval/hooks/approver.py` | Hook that answers the question tool with the recommended option. |
| `eval/hooks/redirect_plans.py` | Hook that moves plan files out of `~/.claude/plans`. |
| `eval/tests/test_approver.py` | Tests for `approver.py`. |
| `eval/tests/test_redirect_plans.py` | Tests for `redirect_plans.py`. |
| `eval/tests/test_summary.py` | Tests for `summary.py`. |
| `eval/tests/test_report.py` | Tests for `report.py`: token-file refusal, the anomaly scan, the records refusal. |
| `eval/tests/test_conclave_agent.py` | Tests for the agent classes. |
| `eval/tests/test_prepare_tasks.py` | Tests for `prepare_tasks.py`: the file allowlist, the network keys, the strip line. |
| `eval/tests/test_check_images.py` | Tests for `check_images.py` with a fake docker: `none`, `present`, `outside`, `error`. |
| `eval/requirements.txt` | The pinned runner version and the venv recipe. |
| `eval/tasklists/2026-05-v1.json` | The May 2026 task list. |
| `eval/tasklists/2026-03-to-05-v1.json` | The March to May 2026 task list. |
| `eval/results/2026-05-v1/sonnet-5-5__cli-2.1.327__fleet-6b4c4cf/meta.json` | First comparison: run metadata. |
| `eval/results/2026-05-v1/sonnet-5-5__cli-2.1.327__fleet-6b4c4cf/records.jsonl` | First comparison: validated records. |
| `eval/results/2026-05-v1/sonnet-5-5__cli-2.1.327__fleet-6b4c4cf/summary.md` | First comparison: report. |

## Safety

- The token lives in `~/.config/conclave-eval/oauth-token`. Keep the folder at mode 700 and the file at mode 600. `TOKEN_FILE` overrides the path.
- Before running, `run_arm.sh` refuses unless the token file is a regular file (not a symlink), owned by you, mode 600, with a single link, and holds exactly one line: `sk-ant-oat` followed by `A-Z a-z 0-9 _ -` only.
- The token goes only into the runner process's environment, as a prefix assignment. It is never on a command line of ours, never passed with `--ae`, `--ak` or `--env-file`, never exported and never written to a file. Inherited shell tracing is switched off first.
- `run_arm.sh` refuses when `.env.local` exists in the worktree root, because the runner loads it.
- Every `CLAUDE_*`, `ANTHROPIC_*` and `MAX_THINKING_TOKENS` variable of the caller is removed before the runner starts. `check_tasks.sh` does the same and refuses if `CLAUDE_CODE_OAUTH_TOKEN` is set.
- After each job, `run_arm.sh` searches the whole worktree for the literal token. On a hit, or when the search cannot read everything, it prints only a count and exits 3 (as it also does when records are refused for token-like text). It then scans the job folder for entries that are not regular files or folders, are setuid or setgid, are owned by another user, or cannot be read, and exits 4 on any anomaly, a failed scan, or any other records failure. Records are written only after a clean search and scan. After 3 or 4, launch nothing more.
- `bypassPermissions` is used only inside disposable task containers.

Residual risks:

- The model in the container can reach the token, since the CLI there needs it.
- The token cannot be revoked and expires about a year after creation.
- The numbers in the records come from a log the container writes. A container that falsified it could change cost and token figures.
- The token search finds the literal value only, not an encoded copy.
- Two windows stay on the open network: after the agent phase and after grading. In each, the container's default public setting comes back for at least 2 seconds.
- Open item, to decide BEFORE the next paid run: DNS passes in every network mode. A free probe in allowlist mode resolved `example.com` while HTTPS to it was blocked, so a model could leak data through DNS queries. ICMP is untested, because `ping` is missing in the image.

## How to run it

### Requirements

- Docker.
- `uv`, and Python 3.12 or newer for the venv.
- A Claude subscription.

Run every command from the worktree root.

### 1. Create the venv

```bash
uv venv eval/.venv && uv pip install --python eval/.venv/bin/python -r eval/requirements.txt
```

### 2. Create the token file

```bash
claude setup-token
```

Save the printed token in the token file, and nowhere else. `cat` reads the paste from the terminal, so the token stays out of shell history:

```bash
mkdir -p ~/.config/conclave-eval
chmod 700 ~/.config/conclave-eval
( umask 077; cat > ~/.config/conclave-eval/oauth-token )
# paste the token, press Enter, then Ctrl-D
chmod 600 ~/.config/conclave-eval/oauth-token
```

### 3. Get the dataset

The set downloads without sign-in. In export mode (the default), the runner writes `<output-dir>/<dataset-name>/<task-name>/`:

```bash
eval/.venv/bin/harbor download swe-rebench/swe-rebench-leaderboard -o eval/.runs/tasks
```

The help also accepts a pinned form, `org/name@ref`. `prepare_tasks.py` checks each instruction against the sha256 in the task list, so a task that changed since the list was made is refused.

### 4. Prepare tasks

Usage: `prepare_tasks.py <tasklist.json> <candidates|tasks> <source-dir> <out-dir>`. `<source-dir>` is the downloaded dataset folder. `<out-dir>` must not exist. Exit 1 on any refusal, with nothing left behind.

```bash
# all candidates, for the free checks
python3 -I -B eval/src/prepare_tasks.py eval/tasklists/2026-05-v1.json candidates <source-dir> eval/.runs/tasks/2026-05-v1-candidates

# the final tasks, for the paid runs
python3 -I -B eval/src/prepare_tasks.py eval/tasklists/2026-05-v1.json tasks <source-dir> eval/.runs/tasks/2026-05-v1

# the same for the March to May list (each Dockerfile gets the strip line)
python3 -I -B eval/src/prepare_tasks.py eval/tasklists/2026-03-to-05-v1.json candidates <source-dir> eval/.runs/tasks/2026-03-to-05-v1-candidates
python3 -I -B eval/src/prepare_tasks.py eval/tasklists/2026-03-to-05-v1.json tasks <source-dir> eval/.runs/tasks/2026-03-to-05-v1
```

With the download of step 3, `<source-dir>` is `eval/.runs/tasks/swe-rebench-leaderboard`.

### 5. Free checks

Usage: `eval/scripts/check_tasks.sh <tasks-dir> <job-prefix>`. The tasks folder must be under `eval/.runs/tasks/` and hold only task folders. The prefix is 1 to 40 letters, digits, `_` or `-`. It runs the jobs `<prefix>-oracle` and `<prefix>-nop` and may pull the task images.

```bash
eval/scripts/check_tasks.sh eval/.runs/tasks/2026-05-v1-candidates list1
eval/scripts/check_tasks.sh eval/.runs/tasks/2026-03-to-05-v1-candidates list3
```

One line per task:

```text
RESULT <task> oracle=<0|1|none> nop=<0|1|none> leak=<CLEAN|LEAK|ERROR> agentfiles=<none|present|outside|error>
```

`agentfiles` checks the base image, before the strip line runs. `none`: no agent file. `present`: agent files under `/testbed/` only. `outside`: a match at `/CLAUDE.md`, `/CLAUDE.local.md`, `/AGENTS.md`, `/.claude`, `/root/.claude` or `/etc/claude-code`, whatever `/testbed/` holds. `error`: the count failed or gave unreadable output.

A usable task shows `oracle=1 nop=0 leak=CLEAN`, with `agentfiles=none`, or `agentfiles=present` when its list strips agent files. A `none` reward gets one rerun of that task. Exit 0 ran to the end, 2 refused before running, 4 anomaly in a job folder. If the image-check step fails, the script exits with that step's own non-zero code. The output of the runner, `leak_check.sh` and docker goes to `eval/.runs/<prefix>-check.log`.

### 6. Run one arm (paid)

Usage: `eval/scripts/run_arm.sh <plain|fleet> <job-name> <tasks-dir> [extra runner arguments]`.

| Variable | Meaning |
|---|---|
| `MODEL` | Required. The model name. |
| `BUDGET` | Required. Per-trial CLI cap in dollars, for example `2.00`. |
| `SKILL_PREFIX` | Fleet only, optional, may be empty. Default `/conclave:implement `. |
| `PROBE=1` | Adds every tool call to the printed summary. |
| `TOKEN_FILE` | Default `~/.config/conclave-eval/oauth-token`. |
| `HARBOR_BIN` | Default `eval/.venv/bin/harbor`. |

Extra arguments allowed: `-n <count>` (concurrent trials), `-i <task>` (task name or glob), `--disable-verification`. Each trial gets one attempt.

```bash
MODEL=claude-sonnet-5-5 BUDGET=1.00 eval/scripts/run_arm.sh plain cmp1-plain-r1 eval/.runs/tasks/2026-05-v1 -n 3
MODEL=claude-sonnet-5-5 BUDGET=2.50 eval/scripts/run_arm.sh fleet cmp1-fleet-r1 eval/.runs/tasks/2026-05-v1 -n 3
```

Repeat with `r2`, `r3` and so on for more rounds. `summary.py` expects the names `cmp1-<plain|fleet>-r<1-99>` and the caps 1.00 and 2.50.

Exit codes: 0 run completed, nothing found (round job: complete and archived); 2 refused before running; 3 token found, search incomplete, or records refused for token-like text; 4 anomaly in a trial folder, a failed scan, any other records failure, or a failed prune, completeness check or archive; 5 round job incomplete, resumable; otherwise the runner's exit code. Records are written only after a clean search and scan. The job folder is `eval/.runs/jobs/<job-name>/`, with `records.jsonl` inside. Only one `-i` is allowed.

Run state is kept in `eval/.runs/meta/<job>.json`, with `<job>.lock` held for the whole script. Both are ignored by git.

#### Round jobs and the archive

A round job is named `cmp1-plain-rN` or `cmp1-fleet-rN` (N 1-99), runs the full list (no `-i`, no `--disable-verification`), and its arm must match the name. After the records, it checks that every task has one finished trial. If so, the job is archived once to:

```text
eval/results/<list>/<model minus claude->__cli-<cli>__fleet-<plugin_version>/runs/<job>/
```

The folder holds `records.jsonl` and `run.json`, with the keys `job`, `arm`, `round`, `list`, `model`, `cli`, `plugin_version`, `commit`, `fleet_version`, `budget`, `started`, `archived`, `trials`, `reruns`, `pruned`. They are written once and never overwritten. Any other job prints `not archived` and is never archived. Commit `eval/results/` yourself after a complete run.

- The fleet version is the `version` in `.claude-plugin/plugin.json`. Bump it on every fleet change, or runs of different fleets pool into one folder. `commit` in `run.json` shows which commits were pooled (`commits` in the summary meta).
- Round numbers must be unique per result folder. Plain `rN` pairs with fleet `rN`.

#### Exit 5 and resume

Exit 5 means the round job is incomplete (a missing, cut or duplicate trial) and can be resumed. The script prints the command to use after the limit has reset:

```bash
MODEL=claude-sonnet-5-5 BUDGET=1.00 eval/scripts/run_arm.sh plain cmp1-plain-r1 eval/.runs/tasks/2026-05-v1 -n 3
# exit 5: check `docker ps` for leftover containers of the job, then
RESUME=1 MODEL=claude-sonnet-5-5 BUDGET=1.00 eval/scripts/run_arm.sh plain cmp1-plain-r1 eval/.runs/tasks/2026-05-v1
```

- Allowed only when the last exit was 5, a runner (harbor) error, or an interrupted run (Ctrl-C). Refused after 0, 2 (as recorded), 3 and 4.
- Same arm, job, tasks folder, `MODEL` and `BUDGET` as the first run. No extra arguments: the job's own are replayed.
- In order: token search, anomaly scan, config check, deletion of the cut trials and `records.jsonl`, then `harbor job resume`.
- A trial counts as cut when it has no `result.json` (`no-result`), no `finished_at` (`unfinished`), a `CancelledError` (`cancelled`), `ApiUsageLimitError` (`usage-limit`) or `ApiRateLimitError` (`rate-limit`) exception, or a `NonZeroAgentExitCodeError` whose host-side log ends in a limit error (`limit-text`). A limit text in the agent's own log alone does not count.
- At most 3 reruns per task.
- Check `docker ps` for leftover containers of the job before resuming.

#### Manual recovery

- Duplicate trials for a task need manual handling.
- A trial folder without `config.json` (a Harbor crash) blocks the prune with exit 4. Remove it by hand.
- A meta file without a job folder (harbor failed before creating it): delete the meta file.
- Archive failure: fix the cause, then run by hand `python3 -I -B eval/src/report.py archive <job-dir> <token-file> eval/.runs/meta/<job>.json`.

### 7. Summary

The out-dir must be absent or empty. Exit 0 written, 2 refused.

```bash
python3 -I -B eval/src/summary.py eval/tasklists/2026-05-v1.json <out-dir> eval/.runs/jobs/cmp1-plain-r1 eval/.runs/jobs/cmp1-fleet-r1
```

To aggregate the archived rounds of one result folder (rerun it after more runs land):

```bash
python3 -I -B eval/src/summary.py eval/tasklists/<list>.json eval/results/<list>/<folder>
```

It rewrites `meta.json`, `records.jsonl` and `summary.md` in that folder. Leftover `.tmp` files make it refuse until they are removed.

### 8. Tests

```bash
python3 -I -B eval/tests/test_approver.py
python3 -I -B eval/tests/test_redirect_plans.py
python3 -I -B eval/tests/test_summary.py
python3 -I -B eval/tests/test_report.py
python3 -I -B eval/tests/test_prepare_tasks.py
python3 -I -B eval/tests/test_check_images.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=eval/src eval/.venv/bin/python -m unittest eval/tests/test_conclave_agent.py
```

### 9. Cleanup

Delete the token file, then remove the task images:

```bash
rm ~/.config/conclave-eval/oauth-token
docker image ls --format '{{.Repository}}:{{.Tag}}' | grep '^swerebench/' | xargs docker image rm
```

### Practical notes

- Disable machine sleep during paid runs. A suspended machine inflates agent times.
- Give each paid run its own spending cap.
- `eval/scripts/smoke.sh` spends real money too.

## Results

Each comparison lands in `results/<list>/<model>__cli-<version>__fleet-<plugin version>/`, with `records.jsonl`, `meta.json`, `summary.md` and the archived `runs/<job>/`. See [`results/`](results/).

## Limits

- Few usable tasks in the first list: 8 of the 20 candidates. Ten were dropped for agent files in the repository, two because the reference fix does not grade 1 with grading offline. A thirteenth task (`youssofal__mtplx-21`) was removed earlier by the text screen, before the 20 candidates were fixed.
- The second list holds 99 tasks over March to May 2026, out of 109 candidates: 7 dropped because the reference fix does not grade 1 with grading offline, 2 because grading needs the network, 1 because the leak and agent-file checks gave `error`. `youssofal__mtplx-21` was again removed by the text screen.
- No task is newer than the model's training cutoff (June 2026), so the model may have seen the fixes.
- Agent times are unreliable if the machine suspends during a run.
- Under a subscription, cost has no independent source: it comes from the run log only.
