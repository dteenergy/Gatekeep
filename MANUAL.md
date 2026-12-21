# Gatekeep User Manual

## 1. What Gatekeep Is

Gatekeep is a per-user Python command-line application for applying a
spec-driven, test-driven workflow to a target Python repository. It is intended
to coordinate a Coordinator, Implementer, and Reviewer model while keeping
verification, Git policy, evidence, permissions, persistence, and the human
decision in deterministic Gatekeep code.

Gatekeep coordinates a full three-role workflow: it selects the next eligible
task, creates an isolated branch and worktree, runs Coordinator, Implementer,
and Reviewer model sessions over a pooled local loopback HTTP transport,
performs authoritative Gatekeep-owned RED and GREEN pytest runs, validates
reviews and retry loops, and stops at `GATE`, `BLOCKED`, `INTERRUPTED`, or a
terminal state. `accept` and `reject` execute journaled Git transactions, and
`proposal`, `resume`, `rewind`, `restart`, and `abandon` provide full recovery
and contract-proposal workflows through the CLI.

## 2. Requirements

Install the following on the computer where Gatekeep will run:

- Python 3.11 or newer
- Git 2.30 or newer
- `uv`
- Linux or macOS

Windows is supported only on a best-effort basis through WSL2. Repositories and
the Gatekeep installation must be on the Linux filesystem.

A target project must:

- be a Git repository with at least one commit;
- be a Python project;
- use pytest;
- provide four contract files: PRD, SPEC, TODO, and MEMORY;
- be writable by the current user.

Model-driven execution requires an OpenAI-compatible endpoint. Gatekeep
accepts only HTTP(S) loopback endpoints such as `http://localhost:11434/v1` or
`http://127.0.0.1:11434/v1`.

## 3. Installation

### 3.1 Install from a Source Checkout

You can run Gatekeep directly from a repository checkout:

```bash
git clone https://github.com/dteenergy/Gatekeep.git
cd Gatekeep
uv sync
```

On shared Linux hosts where the default `uv` cache directory is read-only,
override it with `export UV_CACHE_DIR="$PWD/.uv-cache"` before running
`uv sync`.

Verify the installation:

```bash
./gatekeep --help
uv run pytest
```

The included `gatekeep` launcher runs Gatekeep through `uv` from the checkout.
Keep the checkout available while using this installation method.

### 3.2 Build a Package

From the Gatekeep repository:

```bash
uv sync
uv run pytest
uv build
```

The distributions are written to `dist/`. Transfer the wheel
(`gatekeep-<version>-py3-none-any.whl`) and, when needed, a source distribution
to the other computer through an approved DTE transfer mechanism.

Verify the source checkout before packaging:

```bash
git status --short
git rev-parse HEAD
shasum -a 256 dist/*
```

### 3.3 Install a Wheel on Another Computer

After installing Python and `uv` on the receiving computer:

```bash
uv tool install /approved/transfer/path/gatekeep-<version>-py3-none-any.whl
gatekeep --help
```

If package downloads are prohibited or unavailable, place all required
dependency wheels in an approved local directory and install from that source
according to the environment's internal package policy.

Do not remove the original source checkout until the installed command passes
the verification in this manual.

## 4. State and Configuration Locations

Gatekeep uses a per-user state directory. The default is:

```text
<Gatekeep install directory>/state/
```

Choose another location with either:

```bash
export GATEKEEP_HOME="$HOME/.gatekeep"
```

or:

```bash
gatekeep --gatekeep-home "$HOME/.gatekeep" <command>
```

The state directory contains:

```text
registry.json
projects/
  <project-id>/
    state.json
    events.jsonl
    rounds/<n>/
      evidence.json
      review.json
      trace.jsonl
```

State transitions are written atomically (`write-temp` + `os.fsync` + `rename`)
with a `schema_version`, and `events.jsonl` is maintained as an $O(1)$
append-only journal. `evidence.json` records `config_hash`, `contract_hashes`,
`prompt_hashes`, `red_result`, `freeze_hashes`, `green_result`, `diff_stats`,
`loop_counts`, and `no_progress_flags`. Do not edit these files manually.

Gatekeep resolves configuration in layers:

1. built-in defaults;
2. `<Gatekeep install directory>/config.yaml` user defaults;
3. `<target repository>/.gatekeep/config.yaml` project overrides.

Start from [`config.example.yaml`](config.example.yaml):

```bash
cp config.example.yaml config.yaml
```

Validate it before registering a project:

```bash
gatekeep config validate --user config.yaml
```

When using a source checkout, `./gatekeep` is equivalent to the installed
`gatekeep` command in the examples below.

## 5. Prepare a Target Repository

A target repository must contain contract files at the paths selected in its
configuration.

For this default example:

```text
PRD.md
SPEC.md
TODO.md
MEMORY.md
```

The equivalent project override is:

```yaml
target:
  contracts:
    prd: PRD.md
    spec: SPEC.md
    todo: TODO.md
    memory: MEMORY.md
  test_command: "uv run pytest"
  write_paths:
    implementer: ["src/**", "tests/**"]
  test_paths: ["tests/**"]
```

If the contracts are under `docs/`, configure their full relative paths. When
`target.test_command` uses a bare executable name such as `pytest` that is not
on `PATH`, Gatekeep automatically falls back to the active Python interpreter's
`bin/` directory.

### 5.1 SPEC Criteria

By default, acceptance criteria use the `AC-n` format:

```markdown
## AC-1: Empty input

The command shall reject empty input.
```

Criterion IDs can be customized with `conventions.criterion_id`.

### 5.2 TODO Tasks

Gatekeep expects Markdown checkbox task lines. The recommended format is:

```markdown
# Phase1

- [ ] T001 Validate input — AC-1 — depends: none
- [ ] T002 Render result — AC-2 — depends: T001
```

The identifiers and phase/branch conventions are configurable. Gatekeep
selects the first unchecked eligible task in file order whose dependencies are
already checked.

A task is ineligible if:

- it references a criterion absent from SPEC;
- a declared dependency is not complete.

### 5.3 MEMORY

`MEMORY.md` is an append-only human-acceptance record. Models must not rewrite
or replace it.

### 5.4 Python Source Layout and pytest Configuration

Before running Gatekeep on a greenfield Python target repository, ensure
`pytest` can resolve imports from your source root and recognizes the
`@pytest.mark.criterion` marker.

Commit a minimal `pyproject.toml` and package `__init__.py` to the target
repository's base branch:

```toml
[project]
name = "your-package"
version = "0.1.0"
requires-python = ">=3.12"

[tool.pytest.ini_options]
pythonpath = [".", "src"]
testpaths = ["tests"]
markers = ["criterion: SPEC acceptance criterion traceability"]
```

```bash
mkdir -p src/your_package tests
touch src/your_package/__init__.py
```

Also commit a `.gitignore` excluding Python bytecode and test caches so test
runs never leave untracked artifacts in the worktree:

```gitignore
__pycache__/
*.py[cod]
.pytest_cache/
```

Without `pythonpath` configured (or an editable install in the test environment),
`pytest` will fail to import modules under `src/` during GREEN verification even
when the Implementer writes the code to the right path, and the Implementer may
fall back to invalid workarounds during RED. Gatekeep also sets
`PYTHONDONTWRITEBYTECODE=1` when running tests to avoid polluting worktrees with
`.pyc` files.

## 6. Register a Project

From a committed Git repository:

```bash
gatekeep project add /path/to/target --alias my-app
```

Gatekeep computes the repository fingerprint, assigns a stable `gk-` project
ID, records the project in the registry, and creates:

```text
<target>/.gatekeep/project.yaml
```

Aliases must be unique. Task commands always require an explicit alias; there
is no implicit current project.

List registered projects:

```bash
gatekeep project list
```

Remove a registry entry:

```bash
gatekeep project remove my-app
```

If the repository moved or was cloned again, relink it only when its root
commit and origin fingerprint still match:

```bash
gatekeep project relink my-app /new/path/to/target
```

## 7. Validate and Select a Task

Validate configuration:

```bash
gatekeep config validate \
  --user /path/to/config.yaml \
  --project /path/to/target/.gatekeep/config.yaml
```

Select the next eligible TODO task:

```bash
gatekeep run my-app
```

`run` parses the contracts, checks active-run capacity, creates a task branch
and worktree, invokes the configured Coordinator, Implementer, and Reviewer
(reusing pooled HTTP connections with configured timeouts and retries,
enforcing `CONTEXT_OVERFLOW` prompt-size limits, and bounding `read_file` to
64 KiB and `run_tests` `stdout`/`stderr` to 32 KiB each), executes
Gatekeep-owned RED and GREEN pytest runs, validates the review with persisted
retry tracking (`review_attempt`, `previous_failure`, and `loop_counts`), and
stops at `GATE`, `BLOCKED`, `INTERRUPTED`, or a terminal state. A successful
normal run prints the persisted gate summary.

Inspect a project:

```bash
gatekeep status my-app
gatekeep status --all
```

Example state:

```text
my-app: GATE; task=T001; awaiting=human gate
```

Display persisted state:

```bash
gatekeep show my-app
gatekeep show my-app --full
```

## 8. Gate Decisions

The `accept` and `reject` commands are allowed only when the persisted task
state is `GATE`.

Accept:

```bash
gatekeep accept my-app
```

Reject:

```bash
gatekeep reject my-app --note "AC-1 lacks an empty-input test"
```

A rejection note is required. Acceptance writes the decision artifact, ticks
TODO, appends MEMORY, commits the round, and fast-forward merges into the base
branch. Rejection commits the note, audit artifacts, and next-round
instructions on the task branch without merging.

### 8.1 Proposals, Recovery, and Overrides

Decide a stored contract proposal:

```bash
gatekeep proposal apply my-app P-001
gatekeep proposal reject my-app P-001
gatekeep proposal defer my-app P-001
```

Resume a stopped, blocked, or interrupted task (note required):

```bash
gatekeep resume my-app --note "resolved spec question"
gatekeep resume my-app --from GREEN_VERIFY --dirty-action keep --note "continue after interrupt"
```

Rewind to a prior round, restart the task, or abandon it (note required):

```bash
gatekeep rewind my-app --round 1 --note "rework from round 1"
gatekeep restart my-app --note "start fresh on task"
gatekeep abandon my-app --note "superseded by new requirement"
```

## 9. Trace and Diagnostics

When a trace exists for the active task, display it with:

```bash
gatekeep trace my-app
gatekeep trace my-app --task T001
gatekeep trace my-app --task T001 --round 1
```

Task and round filters must match the active state. Traces use an incremental
$O(T)$ JSONL format: turn 1 records the initial `messages` and `tools`, while
subsequent turns record only `delta_messages`. Every `response` entry includes
monotonic `duration_ms` and normalized `prompt_tokens`, `completion_tokens`,
and `total_tokens` (integer or `null`).

Validate the current installation and a source checkout:

```bash
gatekeep --help
gatekeep config validate --user config.yaml
gatekeep status --all
```

For source checkouts, also run:

```bash
uv run pytest
```

## 10. Safety Rules

Gatekeep enforces the following invariants:

1. RED must be verified and test files frozen before implementation.
2. Verdict evidence comes from Gatekeep-owned runs, not model claims.
3. Models cannot edit PRD or SPEC.
4. TODO and MEMORY mutations are acceptance-gated.
5. Git commits must not occur before the human decision.
6. Merges are fast-forward only and are not pushed automatically.
7. Overrides require a note and must preserve history.
8. Review scores require justification.
9. Models receive permission-checked tools with bounded output caps (`64 KiB` `read_file`, `32 KiB` `run_tests` stdout/stderr), never shell access.
10. Model endpoints must be local loopback endpoints, and prompts exceeding a role's configured `num_ctx` are rejected with `CONTEXT_OVERFLOW`.

These rules must not be disabled through configuration.

## 11. Command Reference

```text
gatekeep project add <path> --alias <name>
gatekeep project list
gatekeep project relink <alias> <path>
gatekeep project remove <alias>

gatekeep config validate [--user <path>] [--project <path>]

gatekeep run <alias>
gatekeep status [<alias>] [--all]
gatekeep show <alias> [--full]
gatekeep trace <alias> [--task <id>] [--round <number>]

gatekeep accept <alias>
gatekeep reject <alias> --note "<reason>"

gatekeep proposal {apply|reject|defer} <alias> <proposal_id>
gatekeep resume <alias> --note "<reason>" [--from <checkpoint>] [--dirty-action {keep|discard}]
gatekeep rewind <alias> --round <number> --note "<reason>"
gatekeep restart <alias> --note "<reason>"
gatekeep abandon <alias> --note "<reason>"
```

## 12. Receiving-Computer Smoke Test

Use a disposable target repository:

```bash
mkdir /tmp/gatekeep-smoke
cd /tmp/gatekeep-smoke
git init
git config user.name "Gatekeep Smoke"
git config user.email "gatekeep-smoke@example.invalid"

cat > PRD.md <<'EOF'
# Smoke PRD
EOF

cat > SPEC.md <<'EOF'
## AC-1

The smoke task shall be selectable.
EOF

cat > TODO.md <<'EOF'
# Phase1

- [ ] T001 Smoke task — AC-1 — depends: none
EOF

cat > MEMORY.md <<'EOF'
# Memory
EOF

mkdir .gatekeep
cat > .gatekeep/config.yaml <<'EOF'
target:
  contracts:
    prd: PRD.md
    spec: SPEC.md
    todo: TODO.md
    memory: MEMORY.md
EOF

git add .
git commit -m "initial contracts"
```

Register it:

```bash
gatekeep \
  --gatekeep-home /tmp/gatekeep-state \
  project add /tmp/gatekeep-smoke \
  --alias smoke

```

Before `run`, configure `endpoint` to an OpenAI-compatible loopback service
that serves the Coordinator, Implementer, and Reviewer models. Then run:

```bash
gatekeep \
  --gatekeep-home /tmp/gatekeep-state \
  run smoke

gatekeep \
  --gatekeep-home /tmp/gatekeep-state \
  status smoke
```

With a passing scripted/model-driven round, expected status is:

```text
smoke: GATE; task=T001; awaiting=human gate
```

This verifies the installed CLI, Git fingerprinting, registry, contracts,
configuration, task workspace, all three model roles, authoritative RED/GREEN
runs, review validation, persisted state, and gate display.

## 13. Troubleshooting

### `project alias already exists`

Choose a unique alias or remove the old registration:

```bash
gatekeep project remove old-alias
```

### `project fingerprint mismatch`

Gatekeep protects against relinking an alias to the wrong repository. Confirm
that the path is the correct repository or clone with the same root history
and origin.

### `no eligible task`

Check that:

- at least one TODO task is unchecked;
- every criterion ID exists in SPEC;
- all declared dependencies are checked.

### `configuration valid` Fails to Appear

Read the named configuration key and reason in the error. Do not weaken an
invariant through configuration.

### Gate Decision Is Refused

`accept` and `reject` require the persisted state to be `GATE`. `reject` also
requires a non-empty `--note`.

### Model Endpoint Is Rejected

Use a loopback endpoint. Gatekeep intentionally rejects cloud and non-loopback
endpoints.

### `CONTEXT_OVERFLOW` During a Model Session

Gatekeep refuses to send prompts that exceed a role's configured `num_ctx`.
Increase `roles.<role>.num_ctx` in `config.yaml` (if your local model supports
a larger context window) or reduce the size of files/spec sections in scope.

### Truncated Tool Output

To protect small-context local models, `read_file` caps reads at 64 KiB and
`run_tests` caps `stdout` and `stderr` at 32 KiB each, appending an explicit
truncation notice. Run targeted test selections with `run_tests(selection=...)`
to keep diagnostic output concise.

## 14. Further Reference

- [`README.md`](README.md): project overview and current status
- [`PRD.md`](PRD.md): product requirements
- [`SPEC.md`](SPEC.md): acceptance criteria and technical behavior
- [`TODO.md`](TODO.md): implementation task status
- [`INSTRUCTIONS.md`](INSTRUCTIONS.md): development rules
- [`config.example.yaml`](config.example.yaml): full configuration example
- [`LICENSE`](LICENSE): proprietary DTE license notice
