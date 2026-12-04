#!/usr/bin/env bash
# run_arm.sh - run one arm through the eval runner inside the task containers, signed in
# with the subscription OAuth token, then check the trial folders, search for the token and
# print a sanitised summary.
#
# Usage: eval/scripts/run_arm.sh <plain|fleet> <job-name> <tasks-dir> [extra runner arguments]
#        RESUME=1 eval/scripts/run_arm.sh <plain|fleet> <job-name> <tasks-dir>
#   plain  conclave_agent:GuardedClaudeCode    fleet  conclave_agent:ConclaveClaudeCode
#   The tasks folder selects the agent-phase network (its task.toml files declare it).
#   A round job is named cmp1-plain-rN or cmp1-fleet-rN (N 1-99) and runs without -i or
#   --disable-verification: it ends with a completeness check, and a complete job is archived
#   once under eval/results/<list>/<model>__cli-<cli>__fleet-<plugin version>/runs/<job>.
#   RESUME=1 continues a job whose last run exited 5, with a runner error, or died: after the
#   token search, scan and config check it deletes the trials cut by a limit or a cancel (at most
#   3 reruns per task) and runs `job resume`. Same arm, job, tasks folder, MODEL and BUDGET.
#   Run state: eval/.runs/meta/<job>.json, and <job>.lock held for the whole script.
# Env: MODEL (required, one of fixed_lists.MODELS), BUDGET (required, per-trial CLI cap in
#   dollars), SKILL_PREFIX (fleet only, optional; may be empty), RESUME=1 (see above),
#   PROBE=1 (adds every tool call to the summary),
#   TOKEN_FILE (default ~/.config/conclave-eval/oauth-token),
#   HARBOR_BIN (default eval/.venv/bin/harbor).
# Exit: 0 run completed, nothing found (round job: complete and archived); 2 refused before
#   running (meta file left as it was); 3 token found (or the search could not read everything,
#   or the records were refused for token-like text); 4 anomaly in a trial folder, failed scan,
#   any other records failure, or a failed prune, completeness check or archive; 5 round job
#   incomplete, resumable with RESUME=1; otherwise the runner's exit code. After 3 or 4, launch
#   nothing more and report to the user (RESUME=1 is then refused).
#
# The token only ever goes into the runner process's environment: never on a command line,
# never with --ae/--ak/--env-file, never exported here, never written. Never enable set -x.
# First: drop inherited tracing (bash -x, SHELLOPTS=xtrace, BASH_ENV) and keep it from children.
set +x; export -n SHELLOPTS; unset -v BASH_ENV
set -uo pipefail

REFUSED=
refuse() { REFUSED=1; echo "REFUSED: $*" >&2; exit 2; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)" || refuse "cannot find the worktree root"
cd "$ROOT" || refuse "cannot enter $ROOT"

[ $# -ge 3 ] || refuse "usage: eval/scripts/run_arm.sh <plain|fleet> <job-name> <tasks-dir> [extra runner arguments]"
ARM=$1 JOB=$2 TASKS=$3
shift 3
case $ARM in
  plain) AGENT=conclave_agent:GuardedClaudeCode ;;
  fleet) AGENT=conclave_agent:ConclaveClaudeCode ;;
  *) refuse "arm must be plain or fleet" ;;
esac
[[ $JOB =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || refuse "job name: letters, digits, '.', '_' and '-' only"
[ -d "$TASKS" ] || refuse "tasks folder not found: $TASKS"
[ -n "${MODEL:-}" ] || refuse "MODEL is required"
python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import fixed_lists
sys.exit(sys.argv[2] not in fixed_lists.MODELS)' "$ROOT/eval/src" "$MODEL" \
  || refuse "MODEL must be one of eval/src/fixed_lists.py MODELS"
[[ ${BUDGET:-} =~ ^[0-9]+(\.[0-9]+)?$ ]] || refuse "BUDGET is required, in dollars (for example 2.00)"
[ "${RESUME:-}" = 1 ] && [ $# -gt 0 ] && refuse "RESUME=1 takes no extra runner arguments (the job's own are replayed)"
EXTRA=() FILTER= NOVERIFY=
while [ $# -gt 0 ]; do
  case $1 in
    -n) [[ ${2:-} =~ ^[1-9][0-9]*$ ]] || refuse "-n needs a positive integer"
        EXTRA+=("$1" "$2"); shift 2 ;;
    -i) [[ ${2:-} =~ ^[A-Za-z0-9_.*?-]+$ ]] || refuse "-i needs a task name or glob: letters, digits, _ - . * ? only"
        [ -z "$FILTER" ] || refuse "-i may be given once"
        FILTER=$2; EXTRA+=("$1" "$2"); shift 2 ;;
    --disable-verification) NOVERIFY=1; EXTRA+=("$1"); shift ;;
    *) refuse "extra runner argument not allowed (only -n <count>, -i <task>, --disable-verification)" ;;
  esac
done
# Round job: the full list, verified, under a paired-round name (resume: from the meta file).
ROUND=
if [[ $JOB =~ ^cmp1-(plain|fleet)-r([1-9][0-9]?)$ ]]; then
  NAME_ARM=${BASH_REMATCH[1]} NAME_ROUND=${BASH_REMATCH[2]}
  # A round name carries its arm: a fleet run must never be filed under a plain round, or back.
  [ "$NAME_ARM" = "$ARM" ] || refuse "job $JOB is a $NAME_ARM round name but the arm is $ARM"
  [ -z "$FILTER$NOVERIFY" ] && ROUND=$NAME_ROUND
fi
LIST=$(basename -- "$TASKS")
[[ $LIST =~ ^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,80}$ ]] || refuse "tasks folder name: letters, digits, '.', '_' and '-' only"
[ -z "$ROUND" ] || [ "${RESUME:-}" = 1 ] || [ -f "eval/tasklists/$LIST.json" ] \
  || refuse "round job: no task list eval/tasklists/$LIST.json for the tasks folder"
TOKEN_FILE=${TOKEN_FILE:-$HOME/.config/conclave-eval/oauth-token}
HARBOR_BIN=${HARBOR_BIN:-eval/.venv/bin/harbor}
JOBS_DIR=eval/.runs/jobs
JOB_DIR=$JOBS_DIR/$JOB

# 1. Token file, .env.local, job name.
{ [ -f "$TOKEN_FILE" ] && [ ! -L "$TOKEN_FILE" ]; } || refuse "token file missing or not a regular file: $TOKEN_FILE"
read -r T_UID T_MODE T_LINKS < <(stat -c '%u %a %h' -- "$TOKEN_FILE") || refuse "cannot stat the token file"
{ [ "$T_UID" = "$(id -u)" ] && [ "$T_MODE" = 600 ] && [ "$T_LINKS" = 1 ]; } \
  || refuse "token file must be owned by you, mode 600, with a single link"
{ [ "$(LC_ALL=C grep -c '' -- "$TOKEN_FILE")" = 1 ] \
  && [ "$(LC_ALL=C grep -cxE 'sk-ant-oat[A-Za-z0-9_-]+' -- "$TOKEN_FILE")" = 1 ]; } \
  || refuse "token file must hold exactly one line: sk-ant-oat followed by A-Z a-z 0-9 _ - only"
# The runner loads .env.local from its working folder, under our environment.
{ [ -e .env.local ] || [ -L .env.local ]; } && refuse ".env.local exists in $ROOT"

# Meta file eval/.runs/meta/<job>.json: JSON built from argv only (never shell text), created
# with O_EXCL, rewritten through a temp file in the same folder and os.replace.
META=eval/.runs/meta/$JOB.json
META_PY='
import hashlib, json, os, re, secrets, stat, sys
mode, path, *args = sys.argv[1:]

def load(name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            sys.exit(f"{name}: not a regular file")
        return handle.read()

def write(name, meta):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(meta, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        os.unlink(name)
        raise

def save(meta):
    folder, base = os.path.split(os.path.abspath(path))
    tmp = os.path.join(folder, f".{base}.{secrets.token_hex(8)}.tmp")
    write(tmp, meta)
    try:
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise

if mode == "create":  # one argument per key: "" for null, "=value" for a string
    keys = ("job", "arm", "round", "filter", "list", "tasks_dir", "model", "budget",
            "skill_prefix", "cli", "plugin_version", "commit", "fleet_version", "started")
    if len(args) != len(keys) or any(a and a[0] != "=" for a in args):
        sys.exit("meta: bad arguments")
    meta = {key: a[1:] if a else None for key, a in zip(keys, args)}
    meta["round"] = None if meta["round"] is None else int(meta["round"])
    meta.update(reruns={}, pruned=[], last_exit=None, config_sha256=None)
    write(path, meta)
    sys.exit(0)
meta = json.loads(load(path))
if not isinstance(meta, dict):
    sys.exit("meta: not a JSON object")
if mode == "last_exit":
    meta["last_exit"] = int(args[0])
    save(meta)
elif mode == "config_sha256":
    meta["config_sha256"] = hashlib.sha256(load(args[0])).hexdigest()
    save(meta)
elif mode == "resume":  # job arm tasks-dir model budget; prints "<round|-> <fleet_version|->"
    job, arm, tasks, model, budget = args
    g = meta.get
    try:
        same_budget = float(g("budget")) == float(budget)
    except (TypeError, ValueError):
        same_budget = False
    fleet = g("fleet_version")
    rnd, last = g("round"), g("last_exit")
    checks = (
        ("job", g("job") == job), ("arm", g("arm") == arm),
        ("tasks folder", isinstance(g("tasks_dir"), str)
         and os.path.realpath(g("tasks_dir")) == os.path.realpath(tasks)),
        ("MODEL", g("model") == model), ("BUDGET", same_budget),
        ("round", rnd is None or (type(rnd) is int and 1 <= rnd <= 99)),
        ("fleet_version", fleet is None if arm == "plain"
         else isinstance(fleet, str) and bool(re.fullmatch("[0-9a-f]{7,40}", fleet))),
    )
    bad = [key for key, ok in checks if not ok]
    if bad:
        sys.exit("the meta file does not match: " + ", ".join(bad))
    if not (last is None or (type(last) is int and last not in (0, 2, 3, 4))):
        sys.exit("last exit was 0, 2, 3 or 4: resume only after exit 5, a runner error, or a run that died")
    print("-" if rnd is None else rnd, fleet or "-")
else:
    sys.exit("meta: unknown mode")
'
meta() { python3 -I -B -c "$META_PY" "$@"; }

# One process per job: the lock is held until the script ends (the runner inherits it).
mkdir -p eval/.runs/meta || refuse "cannot create eval/.runs/meta"
{ [ -d eval/.runs/meta ] && [ ! -L eval/.runs/meta ]; } || refuse "eval/.runs/meta is not a real folder"
[ -L "eval/.runs/meta/$JOB.lock" ] && refuse "the lock file is a symbolic link"
exec 9>>"eval/.runs/meta/$JOB.lock" || refuse "cannot open the lock file"
flock -n 9 || refuse "job $JOB is running (lock held: eval/.runs/meta/$JOB.lock)"

PLUGIN_PATHS=(.claude-plugin agents skills guidance hooks eval/hooks/approver.py eval/hooks/redirect_plans.py)
# The fleet plugin export of commit $1, never removed: created when absent, compared when present.
ensure_export() {
  local fresh
  EXPORT=$ROOT/eval/.runs/export/$1
  mkdir -p eval/.runs/export && fresh=$(mktemp -d "$ROOT/eval/.runs/export/.new-$1.XXXXXX") \
    && chmod 755 -- "$fresh" || refuse "cannot create a scratch export folder"
  if ! git archive "$1" -- "${PLUGIN_PATHS[@]}" | tar -x -C "$fresh"; then
    rm -rf -- "$fresh"; refuse "plugin export failed"
  fi
  if [ ! -e "$EXPORT" ] && [ ! -L "$EXPORT" ]; then
    mv -T -- "$fresh" "$EXPORT" || { rm -rf -- "$fresh"; refuse "cannot create $EXPORT"; }
  else
    { [ -d "$EXPORT" ] && [ ! -L "$EXPORT" ] && diff -rq --no-dereference -- "$fresh" "$EXPORT" >/dev/null; } \
      || { rm -rf -- "$fresh"; refuse "$EXPORT differs from commit $1 (check it, then delete it by hand)"; }
    rm -rf -- "$fresh"
  fi
}

CLI=2.1.327
AGENT_ARGS=() EXPORT=
if [ "${RESUME:-}" = 1 ]; then
  # 2r. Resume: the job and its meta file exist, match the arguments, and the last exit allows it.
  { [ -d "$JOB_DIR" ] && [ ! -L "$JOB_DIR" ]; } || refuse "no job folder to resume: $JOB_DIR"
  { [ -f "$META" ] && [ ! -L "$META" ]; } || refuse "no meta file for the job: $META"
  STATE=$(meta resume "$META" "$JOB" "$ARM" "$TASKS" "$MODEL" "$BUDGET") || refuse "resume not allowed (see above)"
  read -r ROUND FLEET_SHA <<<"$STATE"
  [ "$ROUND" = - ] && ROUND=
  [ "$ARM" = fleet ] && ensure_export "$FLEET_SHA"
else
  { [ -e "$JOB_DIR" ] || [ -L "$JOB_DIR" ]; } && refuse "job already exists: $JOB_DIR"
  { [ -e "$META" ] || [ -L "$META" ]; } && refuse "meta file already exists: $META"
  PLUGIN_VERSION=$(git show HEAD:.claude-plugin/plugin.json \
    | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["version"])') \
    && [[ $PLUGIN_VERSION =~ ^[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}$ ]] \
    || refuse "cannot read a N.N.N version from .claude-plugin/plugin.json at HEAD"
  COMMIT=$(git rev-parse --short HEAD) || refuse "cannot read HEAD"
  SHA= SP=
  # 2. Fleet arm: the plugin as committed at HEAD.
  if [ "$ARM" = fleet ]; then
    [ -z "$(git status --porcelain -- "${PLUGIN_PATHS[@]}")" ] || refuse "uncommitted changes to the plugin paths"
    SHA=$COMMIT
    ensure_export "$SHA"
    AGENT_ARGS+=(--ak "plugin_src=$EXPORT")
    SP=${SKILL_PREFIX+=$SKILL_PREFIX}
    if [ -n "${SKILL_PREFIX+set}" ]; then
      # JSON-quoted: the runner strips --ak values, which would drop a trailing space.
      AGENT_ARGS+=(--ak "skill_prefix=$(python3 -I -c 'import json, sys; print(json.dumps(sys.argv[1]))' "$SKILL_PREFIX")")
    fi
  fi
fi

# 3. The run. The token is a prefix assignment: in the runner's environment only.
# No CLAUDE_*, ANTHROPIC_* or MAX_THINKING_TOKENS from the caller reaches the runner.
for v in $(compgen -e); do
  case $v in CLAUDE_*|ANTHROPIC_*|MAX_THINKING_TOKENS) unset -v "$v" || refuse "cannot remove $v" ;; esac
done
env -0 | LC_ALL=C grep -zqE '^(CLAUDE_|ANTHROPIC_|MAX_THINKING_TOKENS=)' \
  && refuse "the environment holds a CLAUDE_ or ANTHROPIC_ entry that cannot be removed"
# Every pre-run check has passed: a new run creates its meta file now.
if [ "${RESUME:-}" != 1 ]; then
  meta create "$META" "=$JOB" "=$ARM" "${ROUND:+=$ROUND}" "${FILTER:+=$FILTER}" "=$LIST" "=$TASKS" \
    "=$MODEL" "=$BUDGET" "$SP" "=$CLI" "=$PLUGIN_VERSION" "=$COMMIT" "${SHA:+=$SHA}" \
    "=$(date -u +%Y-%m-%dT%H:%M:%SZ)" || refuse "cannot create the meta file $META"
fi
# From here every exit but a refusal (2) is recorded as last_exit: RESUME=1 then refuses 0, 3, 4.
record_exit() {
  local rc=$?
  [ -z "$REFUSED" ] || return
  meta last_exit "$META" "$rc" \
    || { echo "!!! could not record exit $rc in $META: do not resume this job"; exit $(( rc == 3 ? 3 : 4 )); }
}
trap record_exit EXIT

report() { python3 -I -B "$ROOT/eval/src/report.py" "$@"; }

# Token search: names only, symlinks not followed, devices and FIFOs skipped. On a hit,
# nothing from the trial folders (names included) is printed.
token_search() {
HITS=$(LC_ALL=C grep -rlF -D skip -f "$TOKEN_FILE" -- "$ROOT" 2>/dev/null)
GREP_RC=$?
if [ -n "$HITS" ]; then
  echo "!!! TOKEN FOUND in $(printf '%s\n' "$HITS" | wc -l) file(s) under $ROOT. Launch nothing more."
  echo "!!! List them yourself: grep -rlF -D skip -f \"\$TOKEN_FILE\" $ROOT"
  exit 3
elif [ "$GREP_RC" -ne 1 ]; then
  echo "!!! Token search incomplete (grep exit $GREP_RC: unreadable entries); treated as found."
  exit 3
fi
echo "token search: clean (literal value only; an encoded copy would not be found)"
}

if [ "${RESUME:-}" = 1 ]; then
  # 3r. Token search, scan and config check before anything is deleted; then the prune and
  #     `job resume`, which replays the job's saved config.json (no other argument).
  echo "== resume: arm=$ARM job=$JOB tasks=$TASKS"
  token_search
  report scan "$JOB_DIR" "$TOKEN_FILE" || exit 4
  report config "$JOB_DIR" "$TOKEN_FILE" "$META" "$AGENT" "$MODEL" "${EXPORT:--}" \
    || refuse "the job config.json does not match the meta file and arguments"
  report prune "$JOB_DIR" "$TOKEN_FILE" "$META" || exit 4
  CLAUDE_CODE_OAUTH_TOKEN="$(<"$TOKEN_FILE")" CLAUDE_FORCE_OAUTH=1 PYTHONPATH="$ROOT/eval/src" \
    "$HARBOR_BIN" job resume -p "$JOB_DIR"
  RC=$?
else
  echo "== run: arm=$ARM job=$JOB tasks=$TASKS"
  CLAUDE_CODE_OAUTH_TOKEN="$(<"$TOKEN_FILE")" CLAUDE_FORCE_OAUTH=1 PYTHONPATH="$ROOT/eval/src" \
    "$HARBOR_BIN" run -p "$TASKS" -a "$AGENT" -m "$MODEL" -k 1 -o "$JOBS_DIR" --job-name "$JOB" \
    --ak "version=$CLI" --ak "max_budget_usd=\"$BUDGET\"" \
    "${AGENT_ARGS[@]}" "${EXTRA[@]}"
  RC=$?
  # Pins the config `job resume` would replay; without it RESUME=1 is refused.
  meta config_sha256 "$META" "$JOB_DIR/config.json" 2>/dev/null \
    || echo "note: no job config.json to record; RESUME=1 will be refused for this job"
fi
echo "== runner exit code: $RC"

# 4. Token search first.
token_search

# 5. Trial-folder anomalies, before any summary reads them.
report scan "$JOB_DIR" "$TOKEN_FILE"
ANOMALY=$?

# 6. Summary from the host-only copies and the result files.
report summary "$JOB_DIR" "$TOKEN_FILE"

# 7. One numeric record per trial (records.jsonl), only after a clean search and scan.
[ "$ANOMALY" -eq 0 ] || exit 4
report records "$JOB_DIR" "$TOKEN_FILE" "$JOB" "$ARM" "$BUDGET"
RECORDS=$?
[ "$RECORDS" -eq 3 ] && exit 3
[ "$RECORDS" -eq 0 ] || exit 4

# 8. Round job: archived once every task has one finished trial; else exit 5, resumable.
if [ -n "$ROUND" ]; then
  report complete "$JOB_DIR" "$TOKEN_FILE" "$TASKS"
  COMPLETE=$?
  if [ "$COMPLETE" -eq 5 ]; then
    echo "Resume once the limit has reset (check \`docker ps\` for leftover containers first):"
    printf '  RESUME=1 MODEL=%q BUDGET=%q eval/scripts/run_arm.sh %q %q %q\n' "$MODEL" "$BUDGET" "$ARM" "$JOB" "$TASKS"
    exit 5
  fi
  [ "$COMPLETE" -eq 0 ] || exit 4
  report archive "$JOB_DIR" "$TOKEN_FILE" "$META" || { echo "!!! archive failed; the records stay in $JOB_DIR"; exit 4; }
  exit 0
fi
echo "not archived: not a full-list round job"
exit "$RC"
