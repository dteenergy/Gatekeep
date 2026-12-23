# Gatekeep

**Spec-driven, test-driven coding with three local models and a human at the gate.**

Gatekeep is a per-user Python CLI for enforcing a spec-driven RED → GREEN → review workflow across target repositories. Its intended production architecture uses three local-model roles—a Coordinator, Implementer, and Reviewer—while deterministic Gatekeep code owns verification, permissions, state, evidence, git policy, and the human gate.

> **Status: v1.0 release candidate (ship-ready).** All 75 contract tasks (`T001`–`T075`) and 112 acceptance criteria (`AC-1`–`AC-112`) are implemented and verified across 479 tests: three-role Coordinator → Implementer → Reviewer orchestration, optional per-role loopback endpoints (up to 3 endpoints for multi-GPU / multi-server model combinations), authoritative Gatekeep-owned RED/GREEN verification, model-agnostic multi-model harness hardening, review validation and retry routing, human gate `accept`/`reject`, full recovery and proposal CLI commands (`resume`, `rewind`, `restart`, `abandon`, `proposal`), interruption recovery, and runtime/performance safeguards.

## Source of truth

The repository contracts define the product and development process:

| File | Contract |
|---|---|
| [PRD.md](PRD.md) | Product goals, users, functional requirements (`FR-n`), invariants, and non-goals |
| [SPEC.md](SPEC.md) | Testable implementation requirements (`AC-n`) and concrete schemas/CLI behaviour |
| [TODO.md](TODO.md) | Ordered implementation tasks, dependencies, and completion state |
| [MEMORY.md](MEMORY.md) | Append-only record of accepted project-development decisions |
| [INSTRUCTIONS.md](INSTRUCTIONS.md) | SDD/TDD, engineering, and repository workflow standards |
| [MANUAL.md](MANUAL.md) | End-user installation, CLI guide, SignalForge end-to-end worked example, revert procedures, and troubleshooting |

For target repositories, Gatekeep reads configurable paths for `PRD.md`, `SPEC.md`, `TODO.md`, and `MEMORY.md`. The built-in defaults are under `docs/`; the included [`config.example.yaml`](config.example.yaml) demonstrates Gatekeep's own root-level contract layout.

## Enforced model

```mermaid
flowchart TD
  C[Coordinator: pick next TODO task, create branch, write instructions] --> R[Implementer: write tests]
  R --> RV{Gatekeep: RED verified? freeze tests}
  RV --> G[Implementer: write code]
  G --> GV{Gatekeep: GREEN verified? tests unchanged, in scope}
  GV --> RW[Reviewer: report, 0-100 score with justification]
  RW --> V{Coordinator: validate review}
  V -->|findings| R
  V -->|findings| G
  V --> H[Human gate]
  H -->|accept| A[Coordinator: tick TODO, append MEMORY, commit, merge] --> C
  H -->|reject + notes| N[Coordinator: commit round, write next instructions] --> R
```

| Role | Type | Responsibility |
|---|---|---|
| **Coordinator** | Model | Keeps PRD, SPEC and TODO aligned, directs the Implementer, validates reviews, proposes contract edits, ticks TODO, writes MEMORY.md entries and commit messages, manages the task branch |
| **Implementer** | Model | Writes tests (RED), then code (GREEN) |
| **Reviewer** | Model | Checks code against SPEC and PRD, writes a scored, justified report |
| **Gatekeep** | Code | Runs tests, freezes tests, checks every model action, executes git, persists state |
| **You** | Human | Write the contracts, choose the models, accept or reject every round |

## Invariants

These rules come from the PRD/SPEC and cannot be disabled by configuration:

1. RED is verified and tests are frozen before any implementation code is written.
2. Test evidence comes only from Gatekeep's own runs.
3. Models never edit PRD or SPEC.
4. The only TODO mutation is ticking one task after acceptance. MEMORY.md is append-only and written only on acceptance.
5. Nothing is committed before your decision, and every decision ends in a commit.
6. Merges are fast-forward only. Conflicts stop the run.
7. History is never deleted, and every override needs a note.
8. Every review score comes with a justification.
9. Models receive permission-checked tools, never shell access, and inference endpoints must be local loopback endpoints.

## Current implementation

Implemented and verified across 479 tests (`AC-1`–`AC-112`, `T001`–`T075`):

- Layered, Pydantic-validated configuration with invariant checks (`request_timeout_s`, per-role `num_ctx`, `timeout_s`, `max_turns`, and optional per-role loopback `endpoint` overrides supporting up to 3 local endpoints for multi-GPU / multi-server model combinations).
- SPEC criterion and TODO task parsing, dependency-aware task selection, instruction-packet validation, and package-scoped expansion of referenced production modules and sibling `__init__.py` files in `write_paths`.
- Deterministic state transitions, bounded loops, no-progress detection, graceful `MAX_TURNS` retry/`BLOCKED` routing, single-atomic `os.fsync` state persistence, and $O(1)$ append-only `events.jsonl` journaling.
- Role/state tool permissions, stage-aware write-path error guidance, protected path checks, RED/GREEN verification, immutable frozen-test hashes, and active-Python fallback resolution for bare `test_command` executables.
- Authoritative RED/GREEN diagnostics: in-turn `pytest --collect-only` preflight on `submit_done(stage="RED")` with stage-aware `run_tests` hints, actionable skipped-test rejection in RED (`<skipped>` JUnit detection), JUnit XML matching with or without `tests/__init__.py` and for class-based tests, and bounded pytest failure output + failing test IDs surfaced in `last_failure` (`show --full`).
- Bounded `ToolExecutor` outputs (`64 KiB` cap for `read_file`, `32 KiB` cap each for `run_tests` `stdout`/`stderr` with UTF-8 boundary-safe truncation notices).
- Review schema/verdict validation, independent reference checks (including `start-end` line ranges and comma-separated file locations), trusted configured `min_score`, `review_to_red` worktree non-test reset with blocking Reviewer finding forwarding, and persisted retry context (`review_attempt`, `previous_failure`, real `loop_counts`, and `prompt_hashes` in `evidence.json`).
- OpenAI-compatible local loopback model sessions with single-`system`/single-`user` message assembly (preventing Ollama/OpenAI chat templates such as Qwen3-Coder, Llama 3, and Gemma from dropping mode prompts or retry context), pooled `httpx.Client` transport, configured timeouts and `httpx` retries, repeated-error and low-turn-budget steering hints, pre-flight `CONTEXT_OVERFLOW` prompt-size guard (linear-memory UTF-8 byte counting), and incremental $O(T)$ JSONL traces with normalized token counts (`prompt_tokens`, `completion_tokens`, `total_tokens`, `duration_ms`).
- Project registration, unique aliases, fingerprint-based relinking, per-project state, cross-process atomic locks, and active-run limits.
- Full production CLI including `run`, `accept`, `reject`, `proposal apply|reject|defer`, `resume`, `rewind`, `restart`, `abandon`, `status`, `show [--full]`, and `trace`, with interruption and side-effect recovery parity.

## Requirements

- Linux or macOS; Windows via WSL2 is best-effort.
- Python 3.11+ and Git 2.30+.
- [`uv`](https://docs.astral.sh/uv/) for the development environment and tests.
- A target Python repository using pytest and providing PRD, SPEC, TODO, and MEMORY contract files.
- An OpenAI-compatible **loopback/local** endpoint with tool-calling support.

## Installation and development

```bash
git clone https://github.com/dteenergy/Gatekeep.git ~/tools/gatekeep
cd ~/tools/gatekeep
uv sync
./gatekeep --help
uv run pytest
```

Gatekeep stores state under `<install_dir>/state` by default. Set `GATEKEEP_HOME` or pass `--gatekeep-home <path>` to relocate it.

## Current CLI

```bash
./gatekeep project add ~/projects/my_app --alias app   # register a target project
./gatekeep project list
./gatekeep project relink app ~/projects/my_app
./gatekeep project remove app

./gatekeep config validate --user config.yaml
./gatekeep run app                    # orchestrate the next task through GATE
./gatekeep status app
./gatekeep status --all
./gatekeep show app [--full]
./gatekeep trace app [--task T001] [--round 1]

./gatekeep accept app                 # permitted only from GATE
./gatekeep reject app --note "..."    # permitted only from GATE; note required

./gatekeep proposal apply|reject|defer app P-001
./gatekeep resume app --note "..." [--from <checkpoint>] [--dirty-action keep|discard]
./gatekeep rewind app --round 1 --note "..."
./gatekeep restart app --note "..."
./gatekeep abandon app --note "..."
```

Example `config.yaml`:

```yaml
endpoint: http://localhost:11434/v1
request_timeout_s: 600
max_active_runs: 1

roles:
  coordinator:
    model: "your-coordinator-model"
    num_ctx: 65536
  implementer:
    model: "your-implementer-model"
    num_ctx: 32768
  reviewer:
    model: "your-reviewer-model"
    num_ctx: 32768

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

review:
  min_score: 80
```

See [`config.example.yaml`](config.example.yaml) for the complete schema. User defaults are read from the install directory's `config.yaml`; a registered target may provide `.gatekeep/config.yaml` overrides.

### Model–GPU combinations (up to 3 local endpoints)

Each role inherits the top-level `endpoint` unless `roles.<role>.endpoint` is set to another local loopback URL (`127.0.0.1`, `localhost`, or `[::1]`):

- **1-endpoint (single GPU or single large-VRAM GPU with resident models):** omit per-role `endpoint`; all roles share `http://127.0.0.1:11434/v1`.
- **2-endpoint (e.g. 2 GPUs):** keep two roles on the default `:11434` and point the third role (e.g. `implementer`) to `endpoint: http://127.0.0.1:11435/v1`.
- **3-endpoint (1 dedicated GPU/server per role):** point `coordinator`, `implementer`, and `reviewer` to `:11434`, `:11435`, and `:11436` respectively.

Because Gatekeep executes roles sequentially (`Coordinator → Implementer → Reviewer`), separate endpoints do not parallelize role inference; they eliminate model-eviction/reload overhead between roles when models do not fit simultaneously in one GPU's VRAM. See [MANUAL.md §12.6](MANUAL.md#126-multi-gpu-and-multi-endpoint-topologies-up-to-3-endpoints) for server launch, teardown, and benchmarking commands.

## Non-goals

- Cloud model APIs.
- Automatic model selection based on hardware.
- Server administration, shared daemons, or cross-user scheduling.
- Languages other than Python in v1.
- A GUI or web interface.
- Models directly editing PRD or SPEC.
- Automatic pushes or pull-request creation.

## Development

Gatekeep is developed through the contracts it enforces: requirements trace from PRD `FR-n` to SPEC `AC-n`, tests identify their criteria with `pytest.mark.criterion`, and implementation follows RED → GREEN → refactor. Target repositories are not invoked through real models during Gatekeep's own unit suite; model behaviour and git operations use scripted fakes and throwaway repositories.

## License

Proprietary and confidential to DTE Energy. See [LICENSE](LICENSE).
