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

Model-driven execution requires one or more OpenAI-compatible loopback
endpoints (up to one per role) such as `http://localhost:11434/v1` or
`http://127.0.0.1:11435/v1`. Each role inherits the top-level `endpoint` unless
`roles.<role>.endpoint` is set to another local loopback URL, allowing
multi-GPU or multi-server model combinations without an external proxy.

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

## 12. End-to-End Worked Example: SignalForge

This walkthrough demonstrates a complete Gatekeep workflow using **SignalForge**,
a small Python time-series feature engineering and drift-detection project. It
covers the full contract set, two common deployment layouts (co-located under
`/path/to/install` vs. Gatekeep installed in `$HOME` with the target repository
elsewhere), running a three-model local Ollama round to `GATE`, and the
operational learnings captured from running the demo end-to-end.

### 12.1 Target Repository Contracts (`SignalForge`)

Create the five contract files in the root of the `signalforge` repository.
(`PRD.md`, `SPEC.md`, `TODO.md`, and `MEMORY.md` are required by Gatekeep;
`INSTRUCTIONS.md` records repository-level engineering standards.)

**`PRD.md`**
````markdown
# Product Requirement Document (PRD): SignalForge

## Problem Statement
Data science teams need a lightweight, reliable feature engineering and data validation pipeline that transforms raw time-series data into clean, drift-checked ML feature matrices. Unnoticed data drift between historical baseline data and live inference data frequently causes models to fail silently.

## Objectives and Success Metrics
**Objectives**:
- Compute rolling technical/economic indicators using Polars for high performance.
- Implement stateful data drift detection to flag data shifts between baseline and inference.
- Generate forward-looking classification targets based on volatile threshold breaches.

**Success Metrics**:
- Deterministic, unit-tested matrix outputs.
- Graceful failure/logging when input data suffers from critical distribution drift.
- Inference pipeline execution under 500ms for 100k rows.

## Scope (In / Out)
**In Scope**:
- Ingestion and transformation of time-series tabular data.
- Polars-based rolling window feature calculations.
- A stateful validation block using `scikit-learn` or numpy quantile-based metrics.
- Binary target engineering.

**Out of Scope**:
- ML model training or hyperparameter tuning.
- Real-time streaming protocols (e.g., Kafka).
- Complex cloud deployments or distributed databases.

## Users & Use Cases
**Primary User**: Quantitative developers and data scientists building trading or time-series prediction models.
**Use Cases**:
- **Batch Feature Generation:** Processing historical CSV data to generate features for model training.
- **Inference Validation:** Running daily inference data through the pipeline and failing safely if the price distribution has drifted beyond thresholds.
````

**`SPEC.md`**
````markdown
# Technical Specification: SignalForge

## 1. System Architecture
The application consists of three main decoupled modules interacting via strict schemas.

```mermaid
graph TD
    RawData[(Raw Time-Series Data)] --> FE[FeatureExtractor]
    FE --> |Transformed Features| Pipeline[PipelineManager]
    Pipeline --> |Fit Baseline| DD[DriftDetector]
    Pipeline --> |Check Drift| DD
    DD --> |Pass| Output[(Validated Feature Matrix)]
    DD --> |Fail| Alert[VectorDriftError]
```

## 2. Component Design & Interfaces

### A. Data Types & Schemas
Inputs must be a `polars.DataFrame` containing at least the following columns:
- `timestamp`: Datetime
- `asset_id`: String
- `price`: Float64

### B. Class Signatures
```python
import polars as pl
import numpy as np
from typing import List, Dict

class FeatureExtractor:
    def __init__(self, windows: List[int]):
        """
        Initializes the extractor with specific rolling windows (e.g., [5, 20]).
        """
        self.windows = windows

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        """
        Computes rolling returns and volatility per asset_id based on self.windows.
        Adds a binary target column: 1 if the forward 5-step return exceeds
        1.5 * rolling volatility, otherwise 0.
        """
        pass

class DriftDetector:
    def __init__(self, threshold: float = 0.05):
        """
        Initializes the detector with a drift threshold.
        """
        self.threshold = threshold
        self.baseline_stats: Dict[str, np.ndarray] = {}

    def fit(self, df: pl.DataFrame, feature_cols: List[str]) -> None:
        """
        Calculates and stores baseline decile distributions for the specified feature columns.
        """
        pass

    def check_drift(self, df: pl.DataFrame) -> Dict[str, float]:
        """
        Calculates the maximum absolute quantile distance for tracked features against baseline.
        Raises VectorDriftError if threshold is exceeded.
        """
        pass

class PipelineManager:
    def __init__(self, extractor: FeatureExtractor, detector: DriftDetector):
        self.extractor = extractor
        self.detector = detector

    def process_baseline(self, df: pl.DataFrame) -> pl.DataFrame:
        """Extracts features and fits the DriftDetector."""
        pass

    def process_inference(self, df: pl.DataFrame) -> pl.DataFrame:
        """Extracts features and checks for drift before returning."""
        pass
```
* FeatureExtractor: class that implements the extraction of rolling returns and volatility.
* DriftDetector: class that implements threshold based drift detection
* PipelineManager: class that calls FeatureExtractor to extract features and DriftDetector to check for drifts before returning.

## 3. Error Handling
- `VectorDriftError(Exception)`: Raised when inference distribution diverges significantly.
- `MissingColumnError(Exception)`: Raised if raw inputs fail schema verification.
## Acceptance Criteria

- **AC-1** Custom exceptions `VectorDriftError` and `MissingColumnError` shall be defined and importable from `src/`.
- **AC-2** `FeatureExtractor` shall validate required Polars columns (`timestamp`, `asset_id`, `price`), compute rolling features, and generate forward threshold targets.
- **AC-3** `DriftDetector` shall store baseline quantiles in `fit()`, compute drift scores, and raise `VectorDriftError` when drift exceeds the configured threshold in `check_drift()`.
- **AC-4** `PipelineManager` shall orchestrate end-to-end baseline fitting and inference drift checking across `FeatureExtractor` and `DriftDetector`.
- **AC-5** The inference pipeline shall process 100k rows in under 500ms.
````

**`INSTRUCTIONS.md`**
````markdown
# INSTRUCTIONS.md: SignalForge & AI Standards

This document defines the immutable rules of engagement for developing SignalForge. It governs both the architectural design of the software and the collaborative workflow between the developer and the AI assistant.

## Task Categories

### BOOTSTRAP

Purpose:
Create project scaffolding, package structure, configuration,
build system setup, or other foundational artifacts.

Process:

1. Create required structure.
2. Validate structure.
3. Create tests where applicable.
4. Verify expected artifacts exist.

RED/GREEN is not required.

### BEHAVIOR

Mandatory:

RED → GREEN → REFACTOR

## Development Workflow & AI Collaboration
* **CLI-Exclusive Execution:** All development and testing must occur directly via the CLI.
* **Spec-Driven Development (SDD):** `SPEC.md` is the ultimate source of truth. System specifications, API contracts, and data schemas must be explicitly respected.
* **Strict Test-Driven Development (TDD):** Tests strictly dictate implementation. For every task, tests must be written and executed *before* any core implementation logic is authored.
* **RED-GREEN-Refactor Cycle:**
  1. Write failing test (RED).
  2. Write minimum code to pass (GREEN).
  3. Optimize and clean (REFACTOR).
* **Git Version Control & Task Lifecycle:**
  1. Create and checkout a new branch for every new task defined in `TODO.md` (e.g., `git checkout -b task-1-feature-extractor`).
  2. Develop on that branch following the RED-GREEN-Refactor cycle.
  3. Log progress, design tradeoffs, and structural decisions to `MEMORY.md`.
  4. Check off the completed task and its subtasks in `TODO.md`.
  5. Merge the task branch back to `main` upon successful completion.
* **FORBIDDEN:** Implementation before tests, or modifying tests just to pass without requirement changes.

## Core Design Principles
* **Single Responsibility Principle (SRP):** One module, one class, one job.
* **Defensive Programming:** Validate inputs immediately (`MissingColumnError`). Do not swallow exceptions.
* **Extensibility & Simplicity:** Prefer simple solutions. Extract common logic to maintain a single source of truth.


## Language & Environmental Standards
* **Python Ecosystem:** Use `polars` for dataframe manipulation, `numpy` and `scikit-learn` for analytical calculations.
* **Type Safety:** Strict type hints are mandatory.
* **Testing:** Use `pytest` for unit and integration testing. Run tests continuously using `pytest --tb=short -v`.
````

**`MEMORY.md`**
````markdown
# Engineering Memory Log

## Architectural Decisions

### Execution Framework & Performance Choices
- **Decoupled State:** Decided to separate `FeatureExtractor` and `DriftDetector` into distinct single-responsibility classes rather than a monolithic pipeline class to maximize test isolation.
- **Polars Over Pandas:** Selected `polars` expression framework for window operations. This guarantees structural speedups on large time-series datasets while keeping code footprints small through method chaining.
- **Drift Strategy:** Opted for a non-parametric quantile distance check (simplified 1D Earth Mover's Distance approach via Deciles) instead of importing complex stats packages. This satisfies the constraint of keeping external package footprint down to `numpy` and `scikit-learn` native constructs.
- **Target Labeling:** Chose dynamic volatility scaling (1.5 * rolling vol) for target generation rather than fixed return percentages to ensure robustness against regimes changes.

## Development Log
````

**`TODO.md`**
````markdown
# SignalForge Development Tasks

## Phase1
- [ ] T001 Create custom exceptions `VectorDriftError` and `MissingColumnError` — AC-1 — depends: none
- [ ] T002 Implement `FeatureExtractor` input schema validation — AC-2 — depends: T001
- [ ] T003 Implement `FeatureExtractor` rolling feature calculations — AC-2 — depends: T002
- [ ] T004 Implement `FeatureExtractor` forward threshold target generation — AC-2 — depends: T003
- [ ] T005 Implement `DriftDetector.fit()` for baseline distributions — AC-3 — depends: T001
- [ ] T006 Implement `DriftDetector.check_drift()` validation logic — AC-3 — depends: T005
- [ ] T007 Implement `PipelineManager` orchestration — AC-4 — depends: T004, T006
- [ ] T008 Performance benchmark for 100k rows inference — AC-5 — depends: T007
````

In addition to the five Markdown files, initialize the target repository with
minimal Python scaffolding, a `.gitignore`, and `.gatekeep/config.yaml` before
the first commit:

```bash
mkdir -p src/signalforge tests .gatekeep
touch src/signalforge/__init__.py

cat > pyproject.toml <<'EOF'
[project]
name = "signalforge"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["polars", "numpy", "scikit-learn"]

[tool.pytest.ini_options]
pythonpath = [".", "src"]
testpaths = ["tests"]
markers = ["criterion: SPEC acceptance criterion traceability"]
EOF

cat > .gitignore <<'EOF'
__pycache__/
*.py[cod]
.pytest_cache/
.venv/
EOF

cat > .gatekeep/config.yaml <<'EOF'
endpoint: http://127.0.0.1:11434/v1
request_timeout_s: 600
max_active_runs: 1

roles:
  coordinator: { model: "gemma4:31b", num_ctx: 32768, temperature: 0.0, max_turns: 20, timeout_s: 600 }
  implementer: { model: "qwen2.5-coder:32b", num_ctx: 32768, temperature: 0.0, max_turns: 20, timeout_s: 600 }
  reviewer: { model: "gemma4:31b", num_ctx: 32768, temperature: 0.0, max_turns: 20, timeout_s: 600 }

target:
  contracts:
    prd: PRD.md
    spec: SPEC.md
    todo: TODO.md
    memory: MEMORY.md
  test_command: "pytest"
  write_paths:
    implementer: ["src/**", "tests/**"]
  test_paths: ["tests/**"]
EOF

git init -b main
git add .
git commit -m "Initial SignalForge contracts and scaffolding"
```

Replace the model names under `roles:` with the models served by your local
Ollama (or other loopback OpenAI-compatible) endpoint.

---

### 12.2 Case A: Gatekeep and Demo Project in `/path/to/install` (Co-located)

Use this layout on shared Linux hosts or project-scoped workspaces where you
want the Gatekeep installation, its state directory, and the target repository
self-contained under one directory tree (for example `/venvs/<user>/demo` or
`/path/to/install`):

```text
/path/to/install/
  gatekeep/
    app/              # Gatekeep source checkout (or venv if installed from wheel)
    state/            # GATEKEEP_HOME (registry.json, projects/<id>/worktrees/)
  signalforge/        # Target Git repository (contracts + src/ + tests/)
```

**1. Install Gatekeep into `/path/to/install`**

From a transferred wheel into an isolated virtual environment:

```bash
mkdir -p /path/to/install/gatekeep/state
export UV_CACHE_DIR="/path/to/install/.uv-cache"

uv venv /path/to/install/gatekeep/venv
uv pip install --python /path/to/install/gatekeep/venv/bin/python \
  /approved/transfer/path/gatekeep-<version>-py3-none-any.whl

export GATEKEEP="/path/to/install/gatekeep/venv/bin/gatekeep"
export GATEKEEP_HOME="/path/to/install/gatekeep/state"
"$GATEKEEP" --help
```

Or from a source checkout at `/path/to/install/gatekeep/app`:

```bash
mkdir -p /path/to/install/gatekeep/state
export UV_CACHE_DIR="/path/to/install/.uv-cache"

git clone https://github.com/dteenergy/Gatekeep.git /path/to/install/gatekeep/app
(cd /path/to/install/gatekeep/app && uv sync)

export GATEKEEP="/path/to/install/gatekeep/app/gatekeep"
export GATEKEEP_HOME="/path/to/install/gatekeep/state"
"$GATEKEEP" --help
```

**2. Register, validate, and run SignalForge**

```bash
cd /path/to/install

"$GATEKEEP" config validate --project /path/to/install/signalforge/.gatekeep/config.yaml
"$GATEKEEP" project add /path/to/install/signalforge --alias demo
"$GATEKEEP" run demo
```

When `T001` completes RED, GREEN, and REVIEW cleanly, Gatekeep prints the gate
summary and stops at `GATE`:

```text
demo: selected T001 Create custom exceptions `VectorDriftError` and `MissingColumnError`; awaiting branch creation
Task: T001  Round: 1  Branch: feature/Phase1-T001-task
Models: coordinator, implementer, reviewer
Criteria: AC-1
Tests: RED: pass; GREEN: pass
Diff: 3 files, +5 -0
Review: score=100; justification=...
Loop: red=1 green=1 review=1
Proposals: none
```

**3. Inspect and decide the gate**

```bash
"$GATEKEEP" status demo
"$GATEKEEP" show demo --full
"$GATEKEEP" trace demo --task T001 --round 1

# Accept and fast-forward merge into main (ticks TODO.md and appends MEMORY.md):
"$GATEKEEP" accept demo

# Or reject with required feedback for round 2:
# "$GATEKEEP" reject demo --note "Add explicit test for MissingColumnError message"
```

Because `GATEKEEP_HOME` is set to `/path/to/install/gatekeep/state`, every
worktree (`state/projects/<project-id>/worktrees/T001`), round artifact, and
trace stays inside `/path/to/install`, leaving `/path/to/install/signalforge`
untouched on `main` until `accept`.

---

### 12.3 Case B: Gatekeep Installed in `$HOME` and Project in Another Folder

Use this layout when Gatekeep is installed once as a per-user CLI tool in your
home directory and manages target repositories located elsewhere on disk (for
example `/work/projects/signalforge`):

```text
$HOME/
  .local/bin/gatekeep           # Installed via `uv tool install`
  .gatekeep/                    # GATEKEEP_HOME (registry.json, projects/, worktrees/)
  gatekeep-config.yaml          # Optional shared user defaults (or ~/.gatekeep/config.yaml)

/work/projects/signalforge/     # Target Git repository in another directory
  .gatekeep/config.yaml         # Project-specific overrides
  PRD.md, SPEC.md, TODO.md, MEMORY.md
  src/signalforge/
  tests/
```

**1. Install Gatekeep in `$HOME`**

From a wheel (recommended for per-user CLI installation):

```bash
uv tool install /approved/transfer/path/gatekeep-<version>-py3-none-any.whl
export PATH="$HOME/.local/bin:$PATH"
export GATEKEEP_HOME="$HOME/.gatekeep"
gatekeep --help
```

Or from a source checkout in `$HOME/gatekeep`:

```bash
git clone https://github.com/dteenergy/Gatekeep.git "$HOME/gatekeep"
(cd "$HOME/gatekeep" && uv sync)
cp "$HOME/gatekeep/config.example.yaml" "$HOME/gatekeep/config.yaml"
# Edit $HOME/gatekeep/config.yaml with your loopback endpoint and role models

export PATH="$HOME/gatekeep:$PATH"
export GATEKEEP_HOME="$HOME/.gatekeep"
gatekeep --help
```

*(Note: when running from a source checkout at `$HOME/gatekeep`, Gatekeep
automatically loads `$HOME/gatekeep/config.yaml` as the user-defaults layer.
When installed via `uv tool install`, place your endpoint and role settings in
each target project's `.gatekeep/config.yaml`, or validate a shared user config
file explicitly.)*

**2. Register and run the external project from `$HOME`**

You do **not** need to `cd` into `/work/projects/signalforge`. Gatekeep always
addresses projects by their registered alias:

```bash
cd "$HOME"

gatekeep config validate --project /work/projects/signalforge/.gatekeep/config.yaml
gatekeep project add /work/projects/signalforge --alias signalforge
gatekeep project list
gatekeep run signalforge
```

**3. Inspect and accept from `$HOME`**

```bash
gatekeep status signalforge
gatekeep show signalforge --full
gatekeep accept signalforge
```

All Gatekeep state and task worktrees live under `$HOME/.gatekeep/projects/<id>/`,
while Git commits and fast-forward merges on `accept` apply directly to
`/work/projects/signalforge`. To manage multiple repositories under different
paths, register each with its own `--alias` and inspect them together with
`gatekeep status --all`.

---

### 12.4 Reverting the Project to a Previous State

Depending on whether the task is still in progress or has already been accepted
into `main`, use one of the following revert paths:

**1. Rewind an active task to an earlier round (preserves history)**

Resets persisted state to `INSTRUCT` at the chosen round, clears loop counters
and round artifacts, and records the override in `events.jsonl`:

```bash
gatekeep rewind demo --round 1 --note "re-run round 1 after updating config"
gatekeep run demo
```

**2. Restart the active task from round 1 (archives the current branch)**

Tags the current task branch as `gatekeep/archive/<branch>/<n>` so prior work
remains recoverable in Git, then resets state to `SELECT` at round 1:

```bash
gatekeep restart demo --note "start T001 fresh after fixing pyproject.toml"
gatekeep run demo
```

**3. Abandon an active task without merging into `main`**

Commits `.gatekeep/<task_id>/round-<n>/abandoned.md` on the task branch and
leaves `main`, `TODO.md`, and `MEMORY.md` unchanged:

```bash
gatekeep abandon demo --note "deferring T001 until spec is revised"
```

**4. Revert an already-accepted task on `main`**

Because `accept` fast-forward merges a single round commit into `main` (code,
checked `TODO.md` item, and appended `MEMORY.md` entry), you can roll it back
safely with standard Git:

```bash
cd /path/to/install/signalforge   # or /work/projects/signalforge
git log --oneline -n 5
git revert <accepted-commit-sha>
```

**5. Full reset of a demo repository to an earlier baseline commit**

When iterating on a disposable demo repo (for example, re-running `T001` from a
clean baseline after testing different models), reset both Git and Gatekeep
state:

```bash
cd /path/to/install/signalforge   # or /work/projects/signalforge

# 1. Inspect project ID and remove any leftover Gatekeep worktrees/branches
gatekeep show demo
git worktree list
# If a task worktree still exists:
git worktree remove --force "$GATEKEEP_HOME/projects/<project-id>/worktrees/T001"
git branch -D feature/Phase1-T001-task 2>/dev/null || true

# 2. Reset main to the desired baseline commit
git log --oneline -n 5
git reset --hard <baseline-commit-sha>

# 3. Clear Gatekeep's project registration and state, then re-register
gatekeep project remove demo
rm -rf "$GATEKEEP_HOME/projects/<project-id>"
gatekeep project add "$PWD" --alias demo
gatekeep run demo
```

---

### 12.5 Key Takeaways and Significant Learnings

Running SignalForge end-to-end across three distinct local Ollama models
exposed several practical requirements and failure modes that are worth keeping
in mind for every project:

1. **Commit Python packaging and `pytest` hygiene before the first `run`.**
   A greenfield repo needs `pyproject.toml` with `pythonpath = [".", "src"]`
   and `markers = ["criterion: ..."]`, an existing `src/<pkg>/__init__.py`, and
   a `.gitignore` excluding `__pycache__/`, `*.py[cod]`, and `.pytest_cache/`.
   Without `pythonpath`, GREEN fails to import `src/` modules even when the
   Implementer writes valid code; without `.gitignore`, test caches pollute
   worktree diffs.
2. **Match `test_command` to an environment that has project dependencies.**
   In SignalForge, `FeatureExtractor` and `DriftDetector` depend on `polars`,
   `numpy`, and `scikit-learn`. Ensure `target.test_command` (e.g. `pytest`,
   `uv run pytest`, or `/path/to/project/.venv/bin/pytest`) executes inside an
   environment where both `pytest` and the project's dependencies are installed.
   On shared Linux hosts with read-only cache directories, set
   `UV_CACHE_DIR` to a writable directory before running `uv`.
3. **Keep `GATEKEEP_HOME` explicit and writable.**
   When installing Gatekeep as a wheel or sharing a host, always export
   `GATEKEEP_HOME` (or pass `--gatekeep-home`) to a writable per-user directory
   such as `$HOME/.gatekeep` or `/path/to/install/gatekeep/state` so registry
   data, round evidence, and worktrees have a predictable home.
4. **Understand the strict RED contract (`AssertionError`, never `ImportError`).**
   In RED, tests must be collected by `pytest` and fail due to unimplemented
   behavior (`AssertionError` or `NotImplementedError`), not module-level
   `ImportError` or syntax errors. When a symbol does not exist yet, tests
   should guard the import in `try/except ImportError` and assert the symbol is
   defined. Gatekeep enforces this in-turn with a `pytest --collect-only`
   preflight on `submit_done(stage="RED")` so models can fix collection errors
   immediately rather than burning a RED retry.
5. **Specify package-root exports clearly in `SPEC.md`.**
   In SignalForge `T001`, `AC-1` required `VectorDriftError` and
   `MissingColumnError` to be importable from `src/` (`src.signalforge`). When
   a task edits a module inside a package, Gatekeep automatically expands
   `packet.write_paths` to include sibling `__init__.py` files within
   `config.target.write_paths.implementer` so the Implementer can re-export new
   symbols during GREEN without hitting a write-path deadlock.
6. **Three different local models work well together — and the Reviewer catches real gaps.**
   During SignalForge `T001`, the Implementer initially wrote tests importing
   from `signalforge.exceptions` rather than the package root `signalforge`.
   The Reviewer caught that gap as a blocking `target: "tests"` finding, routed
   `review_to_red` (which resets non-test edits to `HEAD` and forwards the
   Reviewer's findings into the next RED turn), and the follow-up pass reached
   `GATE` with a 100/100 score (`red=1 green=1 review=1`).
7. **Use `show --full` and `trace` first whenever a task hits `BLOCKED`.**
   `gatekeep show <alias> --full` exposes `last_failure` (including bounded
   pytest output and failing test IDs), `blocked_deliverable`, `review_report`,
   and `loop_counts`. Pair it with `gatekeep trace <alias>` to see exact model
   tool calls before deciding whether to `resume`, `restart`, or tighten a
   contract/config setting.
8. **Clear contracts directly improve smaller local models.**
   Explicit `AC-n` IDs matching between `SPEC.md` and `TODO.md`, accurate
   `depends:` chains, and concrete module/class signatures in `SPEC.md` reduce
   Coordinator ambiguity and keep Implementer sessions well within `max_turns`.

### 12.6 Multi-GPU and Multi-Endpoint Topologies (Up to 3 Endpoints)

Each role (`coordinator`, `implementer`, `reviewer`) inherits the top-level
`endpoint` by default, or may declare its own loopback `endpoint` to target a
dedicated local server process (e.g. separate GPUs or separate vLLM/Ollama
instances):

- **1-GPU / 1-endpoint (e.g. H200 with 2 resident models in Ollama):** set
  `OLLAMA_MAX_LOADED_MODELS=2` and `OLLAMA_NUM_PARALLEL=1` on one Ollama server
  and keep a single top-level `endpoint`.
- **2-GPU / 2-endpoint (e.g. dual L40S, Model A on GPU-0, Model B on GPU-1):**
  ```yaml
  endpoint: http://127.0.0.1:11434/v1   # GPU 0 (Model A)
  roles:
    coordinator: { model: "model-a" }
    reviewer:    { model: "model-a" }
    implementer: { model: "model-b", endpoint: "http://127.0.0.1:11435/v1" }  # GPU 1
  ```
- **3-endpoint (one dedicated server per role):**
  ```yaml
  endpoint: http://127.0.0.1:11434/v1
  roles:
    coordinator: { model: "model-a", endpoint: "http://127.0.0.1:11434/v1" }
    implementer: { model: "model-b", endpoint: "http://127.0.0.1:11435/v1" }
    reviewer:    { model: "model-c", endpoint: "http://127.0.0.1:11436/v1" }
  ```

#### Starting and stopping additional GPU-pinned Ollama servers

To run extra loopback endpoints on separate GPUs without modifying the system
Ollama service on `:11434`:

```bash
# Start a second server pinned to GPU 1 on :11435
CUDA_VISIBLE_DEVICES=1 OLLAMA_HOST=127.0.0.1:11435 ollama serve > /tmp/ollama-11435.log 2>&1 &

# Start a third server pinned to GPU 2 on :11436
CUDA_VISIBLE_DEVICES=2 OLLAMA_HOST=127.0.0.1:11436 ollama serve > /tmp/ollama-11436.log 2>&1 &

# Verify all listeners
ss -tlnp | grep -E '1143[456]'
```

To deactivate the extra endpoints cleanly while leaving `:11434` intact:

```bash
ss -tlnp | grep -E '1143[456]'      # note the PIDs for 11435 and 11436
kill <PID_11435> <PID_11436>
ss -tlnp | grep -E '1143[456]'      # confirm only 11434 remains
nvidia-smi                          # confirm GPU VRAM is freed
```

#### Performance and benchmarking notes

- **Sequential pipeline:** Gatekeep runs roles strictly sequentially
  (`Coordinator → Implementer RED → Implementer GREEN → Reviewer → Coordinator validate`).
  Adding endpoints does **not** parallelize role execution; it only eliminates
  model-eviction and reload latency between roles when multiple models cannot
  stay resident on one GPU.
- **Warmup before timing:** The first run after starting a new endpoint includes
  one-time VRAM load latency. Warm up each endpoint first and compare steady-state
  runs across multiple tasks (`T001`, `T002`, …), verifying residency with
  `OLLAMA_HOST=127.0.0.1:<port> ollama ps`.

Measure wall-clock execution time for any topology with `/usr/bin/time -p` (or
shell `time`) alongside per-turn `duration_ms` recorded in `trace.jsonl`:

```bash
/usr/bin/time -p "$GATEKEEP" run demo
```

## 13. Receiving-Computer Smoke Test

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

## 14. Troubleshooting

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

## 15. Further Reference

- [`README.md`](README.md): project overview and current status
- [`PRD.md`](PRD.md): product requirements
- [`SPEC.md`](SPEC.md): acceptance criteria and technical behavior
- [`TODO.md`](TODO.md): implementation task status
- [`INSTRUCTIONS.md`](INSTRUCTIONS.md): development rules
- [`config.example.yaml`](config.example.yaml): full configuration example
- [`LICENSE`](LICENSE): proprietary DTE license notice
