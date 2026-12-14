# Gatekeep

**Spec-driven, test-driven coding with three local models and a human at the gate.**

Gatekeep runs a Coordinator, an Implementer and a Reviewer, all on local models, in a loop that follows your project's contracts (PRD, SPEC, TODO) and can't skip the RED → GREEN discipline. Every claim a model makes is checked by Gatekeep itself. Every round ends with your decision, and every decision ends in a git commit.

> **Status: pre-alpha, in design.** The [PRD](docs/PRD.md) is drafted. SPEC and TODO come next. Nothing below works yet. It describes the intended behaviour.

---

## Why

Local coding models can write useful code, but they don't reliably follow a process. They report test results they never produced, write outside their scope, and drift from the spec. Gatekeep doesn't trust the models to follow SDD/TDD. It enforces it:

- **The spec is the only source of requirements.** Models can propose PRD/SPEC changes but never make them.
- **Tests come first.** Gatekeep verifies that new tests fail for the right reasons, then freezes them before any code is written.
- **Evidence over claims.** Test results come only from Gatekeep's own runs.
- **You decide.** Nothing is merged without your approval.
- **Everything is traceable.** Prompts, tool calls, test evidence, reviews and decisions are all recorded, and the audit trail lives in git.

## How it works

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

## Rules Gatekeep enforces

These are built into the code. No configuration can turn them off.

1. RED is verified and tests are frozen before any implementation code is written.
2. Test evidence comes only from Gatekeep's own runs.
3. Models never edit PRD or SPEC.
4. The only TODO change is ticking a single checkbox after acceptance. MEMORY.md is append-only.
5. Nothing is committed before your decision, and every decision ends in a commit.
6. Merges are fast-forward only. Conflicts stop the run.
7. History is never deleted, and every override needs a note.
8. Every review score comes with a justification.

## Features (planned for v1)

- **One branch per task**, with each round's audit trail committed under `.gatekeep/<task>/round-N/`
- **Stop and resume anywhere.** After Ctrl+C, a crash or a block, the task resumes from the last checkpoint, or from a point you choose.
- **Contract revisions.** If you edit PRD or SPEC on a blocked task, Gatekeep re-baselines and continues on the same branch.
- **Multiple projects**, each with a stable ID and its own saved state, so you can switch between them across days.
- **Self-contained.** Download it anywhere and run it under your own account, on a laptop or a shared server. No root and no admin.
- **Configurable.** Choose the model for each role, context sizes, endpoint, test command, write paths, loop limits, rubric and minimum score.

## Requirements

- Linux or macOS (Windows via WSL2 on a best-effort basis, with repos on the Linux filesystem)
- Python 3.11+ and git
- An OpenAI-compatible local inference endpoint (e.g. Ollama) serving models that support tool calling
- A Python target project with pytest and the contracts `PRD.md`, `SPEC.md`, `TODO.md` and `MEMORY.md`

## Intended usage

```bash
git clone https://github.com/<your-account>/gatekeep.git ~/tools/gatekeep
cd ~/tools/gatekeep

./gatekeep project add ~/projects/my_app --alias app   # register a target project
./gatekeep run app                                     # start the next TODO task
./gatekeep status --all                                # where every project stopped
./gatekeep accept app                                  # at the gate
./gatekeep reject app --note "AC-32 empty input untested"
./gatekeep resume app                                  # after Ctrl+C, a crash or a block
```

Example `config.yaml`:

```yaml
endpoint: http://localhost:11434/v1
max_active_runs: 1
roles:
  coordinator: { model: "your-coordinator-model", num_ctx: 65536 }
  implementer: { model: "your-implementer-model", num_ctx: 32768 }
  reviewer:    { model: "your-reviewer-model",    num_ctx: 32768 }
review:
  min_score: 80
```

## Non-goals

No cloud model APIs, no automatic hardware-based model selection, no server administration or shared daemon, Python projects only in v1, and no GUI.

## Development

Gatekeep is built with the same process it enforces: SDD/TDD against its own [PRD](docs/PRD.md), SPEC and TODO. The engine is tested against scripted fake models before any real model is used.

Planned build order:
1. Schemas, config and the invariant checks
2. The engine (state machine), tested with fake models
3. Tools, git and verifiers
4. Persistence, recovery and locks
5. The real model runner
6. Project registry

## License

To be decided.
