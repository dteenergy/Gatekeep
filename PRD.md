# Gatekeep — Product Requirements Document (PRD)

| Field | Value |
|---|---|
| Product | Gatekeep |
| Version | PRD v1.0 (draft) |
| Owner | Ioannis Androulakis |
| Date | 2026-12-14 |
| Status | Draft for review |

---

## 1. Problem

Coding agents that run on local models can produce useful code. Furthermore, local models are generally smaller and can benefit from the combined intelligence of multiple models. In an earlier (v0.1) prototype, models reported RED test results without evidence, mixed tool-call markup into handoff packets, wrote files outside their role, and made review findings that were wrong. Developers who want to automate spec-driven and test-driven development (SDD/TDD) entirely with local models need a tool that:

- follows the project's contracts (PRD, SPEC, TODO) instead of improvising,
- verifies every claim with independent evidence,
- keeps a human in control of every outcome,
- leaves a complete, auditable trail in git.

## 2. Goals

| ID | Goal |
|---|---|
| G-1 | Automate the SDD/TDD cycle for Python projects with three local models in distinct roles. |
| G-2 | Make deviation from SDD/TDD impossible by configuration or by model behaviour. |
| G-3 | Keep the human as the sole authority on task acceptance and on PRD/SPEC content. |
| G-4 | Make every action traceable: what each model did, what was verified, and what the human decided. |
| G-5 | Let a user stop and resume work at any point, across multiple projects, without losing state. |
| G-6 | Run as a self-contained, per-user tool on Linux or macOS with no administrator involvement. |

## 3. Non-goals

| ID | Non-goal |
|---|---|
| NG-1 | Cloud model APIs. All inference is local or on an endpoint the user controls. |
| NG-2 | Selecting models for the hardware automatically. The user chooses models and limits. |
| NG-3 | Server administration, shared daemons, role-based admin, or capacity scheduling across users. Users coordinate hardware use themselves. |
| NG-4 | Languages other than Python in v1. |
| NG-5 | Graphical or web interfaces in v1. |
| NG-6 | Models editing PRD or SPEC. |
| NG-7 | Automatic push to remotes or opening pull requests in v1. |

## 4. Users

| User | Need |
|---|---|
| **Developer (primary)** | Writes the PRD, SPEC and TODO for a Python project, runs Gatekeep to implement tasks, and approves or rejects each round. May work on several projects on different days, on a laptop or a shared server. |
| **Reviewer of the record (secondary)** | A colleague or the developer later, who reads the git history and audit trail to understand what was done and why. |

## 5. Platforms

| Platform | Support |
|---|---|
| Linux | Supported |
| macOS | Supported |
| Windows via WSL2 | Best-effort. Repos and install must be on the Linux filesystem. |
| Native Windows, WSL1 | Not supported |

Runtime: Python 3.11+ and git. Any OpenAI-compatible local inference endpoint (e.g. Ollama).

## 6. Roles

### 6.1 Model roles

| Role | Responsibilities |
|---|---|
| **Coordinator** | Keeps PRD, SPEC and TODO aligned and detects inconsistencies. Picks the next task from TODO and creates its branch. Writes instructions for the Implementer. Validates the Reviewer's report. Proposes PRD/SPEC edits when needed. After acceptance: ticks the TODO box, appends a MEMORY.md entry, writes commit and merge messages, commits and merges. After rejection: commits the round and writes the next round's instructions. After a contract revision: writes an impact report. |
| **Implementer** | Writes tests first (RED), then code (GREEN), following the Coordinator's instructions. Notifies the Reviewer when done. May object to a test that conflicts with the SPEC. |
| **Reviewer** | Reviews the code for consistency against SPEC and PRD, confirms that Gatekeep's test results are all green, and writes a report with findings and a quality score for the Coordinator. |

### 6.2 Gatekeep (the engine)

Deterministic code with no model. It orchestrates the three configured model roles, validates and executes their permission-checked tool calls, runs the tests, freezes tests, checks every model action against permissions and rules, executes git operations, persists authoritative state and evidence, and pauses for the human.

### 6.3 Human

Authors PRD, SPEC and TODO. Chooses models and settings. Accepts or rejects every round. Applies, rejects or defers contract proposals. Overrides resume points.

## 7. Functional requirements

### 7.1 Contracts

| ID | Requirement |
|---|---|
| FR-1 | Gatekeep shall read PRD.md, SPEC.md, TODO.md and MEMORY.md from configurable paths in the target repo. |
| FR-2 | Gatekeep shall use the target project's existing conventions for acceptance-criterion IDs and task/phase IDs, configured as patterns per project. |
| FR-3 | TODO.md shall be a predetermined task list written by the human. Gatekeep shall select the next eligible unchecked task in order, respecting declared dependencies. |
| FR-4 | No model shall modify PRD.md or SPEC.md. The Coordinator may only submit proposals (diff, reason, affected criterion IDs). |
| FR-5 | Proposals shall be shown at the human gate separately from code. The human may apply, reject or defer each one. Applied proposals shall be committed as the human's change. |

### 7.2 Task loop

| ID | Requirement |
|---|---|
| FR-6 | Starting `run <alias>` shall orchestrate each task through rounds of instructions → RED → GREEN → review → review validation → human gate, stopping only at a blocked, interrupted, human-gate, or terminal state. Selecting a task without invoking the required roles and progressing the state machine does not satisfy this requirement. |
| FR-7 | The Implementer shall write tests before any implementation code. Gatekeep shall verify that the new tests fail for acceptable reasons (assertion or not-implemented errors, not syntax or collection errors) and that existing tests still pass. |
| FR-8 | After RED is verified, Gatekeep shall record hashes of the tests (freeze). Any change to frozen tests during GREEN shall fail the round. |
| FR-9 | GREEN shall be verified by Gatekeep's own test run: all tests pass, no regressions, changes only within allowed paths. |
| FR-10 | Test results used by any role or shown to the human shall come only from Gatekeep's test runs, never from a model's claims. |
| FR-11 | The Reviewer shall score each criterion of a configurable rubric and produce an overall quality score from 0 to 100. |
| FR-12 | Every score shall carry a written justification that cites specific criterion IDs, files or findings. A report without justification is invalid. |
| FR-13 | Any blocking finding shall fail the review regardless of the score. The minimum passing score shall be a setting. |
| FR-14 | The Coordinator shall validate the review. A review is invalid if it omits in-scope criteria, cites nonexistent criteria, files or lines, contradicts the evidence, its score is inconsistent with its findings, or it introduces requirements not in SPEC or PRD. Invalid reviews go back to the Reviewer. Valid findings are routed to RED (test issues) or GREEN (code issues). |
| FR-15 | Every internal loop (RED retries, GREEN retries, review retries) shall be bounded by settings. Repeating the same failure with the same diff shall count as no progress and stop the loop. |
| FR-16 | A spec gap, ambiguity or conflict shall stop the task as BLOCKED with the Coordinator's question and any proposal as the deliverable. |

### 7.3 Human gate

| ID | Requirement |
|---|---|
| FR-17 | At the end of every round, Gatekeep shall show a one-screen CLI summary: criteria → tests → results, diff summary, review score with justification and findings, loop counts, open proposals, and (after a rebaseline) the impact report. |
| FR-18 | The human shall accept or reject with a command. Rejection requires a note. |
| FR-19 | On acceptance, the Coordinator shall tick the task's TODO checkbox, append a concise MEMORY.md entry (what was done, decisions made to complete it, commits), write the commit and merge messages, commit, and merge to the base branch. |
| FR-20 | On rejection, the Coordinator shall commit the round's code and audit artifacts with the human's notes, and write instructions for the next round on the same branch. |

### 7.4 Git and audit trail

| ID | Requirement |
|---|---|
| FR-21 | Each task shall have its own branch, named by the Coordinator according to the project's branch convention and validated by Gatekeep. A rework round reuses the existing branch. |
| FR-22 | Nothing shall be committed before the human's decision. Every decision (accept or reject) shall end in a commit. |
| FR-23 | Each round's audit artifacts (instructions, review report, Gatekeep's evidence including test results and freeze hashes, human decision, next instructions, proposals) shall be committed under `.gatekeep/<task>/round-N/` in the target repo. |
| FR-24 | Merges shall be fast-forward only. A conflict, or a branch moved outside Gatekeep, shall stop the run and hand control to the human. |
| FR-25 | The Coordinator shall act on git only through narrow actions (create branch, check out branch, commit, merge). No model shall have shell access. |
| FR-26 | Gatekeep shall validate commit messages, branch names, TODO edits (single checkbox only) and MEMORY.md edits (append only, citing only real IDs and commits) before executing them. |

### 7.5 Contract revision after a block

| ID | Requirement |
|---|---|
| FR-27 | After a task is BLOCKED, the human may revise PRD/SPEC (and TODO) on the task branch beyond any Coordinator proposal, then resume. |
| FR-28 | On resume, Gatekeep shall detect the contract change, commit it as the human's change, and compute the criterion-level differences (added, changed, removed, unchanged). |
| FR-29 | The Coordinator shall produce an impact report and new instructions from the earliest affected stage. Tests for changed or removed criteria are unfrozen; all other frozen tests must stay unchanged. |
| FR-30 | The task shall proceed without a mid-task confirmation. The revised PRD/SPEC diff and the impact report shall be shown at the final gate. |

### 7.6 Persistence and resume

| ID | Requirement |
|---|---|
| FR-31 | Gatekeep shall persist state at every transition so that Ctrl+C, a crash or a block leaves the task at a known checkpoint. |
| FR-32 | Resuming shall continue from the last checkpoint. An interrupted model step is redone, never partially reused. Accept sub-steps shall not be applied twice. |
| FR-33 | Before resuming, Gatekeep shall check the repo fingerprint, branch head, working tree and contract hashes, and shall ask the human how to handle any unexpected difference. |
| FR-34 | The human may resume from an earlier valid checkpoint, rewind to an earlier round, restart the task from scratch, or abandon it. Every override requires a note. |
| FR-35 | Restarting a task shall archive the previous attempt (e.g. as a tag) rather than delete its history. |

### 7.7 Multiple projects

| ID | Requirement |
|---|---|
| FR-36 | A user shall be able to register multiple projects. Each has a stable unique project ID, a repo fingerprint and a user-chosen alias. |
| FR-37 | Each project shall keep its own state, so the user can switch projects across days and resume each where it stopped. |
| FR-38 | A moved or re-cloned repo shall be relinkable after fingerprint verification. |
| FR-39 | Gatekeep shall prevent two concurrent runs on the same repo, and limit the user's concurrent runs to a user setting. |

### 7.8 Installation and configuration

| ID | Requirement |
|---|---|
| FR-40 | Gatekeep shall run from any directory it is downloaded to, under the user's account, with no root access or system services. |
| FR-41 | State shall be kept inside the install directory by default, relocatable by an environment variable. |
| FR-42 | Configuration shall have two levels: user defaults and per-project overrides (models per role, optional per-role local endpoints for multi-GPU / multi-server setups up to 3 endpoints, context sizes, default endpoint, test command, write paths, contract paths, ID and branch patterns, loop limits, rubric, minimum score). |
| FR-43 | Gatekeep shall refuse to send a prompt larger than the role's configured context size. |

### 7.9 Inspectability

| ID | Requirement |
|---|---|
| FR-44 | Gatekeep shall record a full trace of each run: every prompt, response, tool call, token count, duration and result. |
| FR-45 | The user shall be able to list project status, view a task's history, and read any round's trace from the CLI. |

## 8. Invariants (cannot be disabled by configuration)

1. RED is verified and tests are frozen before implementation code is written.
2. Test evidence comes only from Gatekeep's own runs.
3. Models never edit PRD or SPEC.
4. The TODO change is a single checkbox after acceptance. MEMORY.md is append-only and written only on acceptance.
5. Nothing is committed before the human decision, and every decision ends in a commit.
6. Merges are fast-forward only. Conflicts stop the run.
7. History is never deleted. Overrides require a note.
8. Every review score has a justification.

## 9. Success measures

| ID | Measure | Target |
|---|---|---|
| SM-1 | Invariant violations reaching a commit | 0 |
| SM-2 | Interrupted runs that resume to the same final repo state as an uninterrupted run (in Gatekeep's test suite) | 100% |
| SM-3 | Rounds where the human can make a gate decision from the CLI summary without opening other files | Tracked; target to be set after pilot |
| SM-4 | Task acceptance rate per round and average rounds per accepted task | Tracked; baseline from pilot |
| SM-5 | Reviewer score vs human decision agreement | Tracked; used to tune the minimum score setting |

## 10. Assumptions and constraints

- Target projects are Python with a pytest test suite.
- The user has access to one or more local OpenAI-compatible loopback endpoints (up to one per role) serving the chosen models with tool-calling support.
- Users on shared hardware coordinate inference capacity among themselves.
- Gatekeep itself is developed with SDD/TDD: its own PRD, SPEC and TODO, with the engine tested against scripted fake models before real models are used.

## 11. Risks

| Risk | Mitigation |
|---|---|
| Local models produce malformed tool calls or loop | Bounded retries, no-progress detection, schema validation, BLOCKED handoff |
| Models share blind spots (especially if one model serves several roles) | Evidence from Gatekeep's runs, rubric with justification, human gate |
| Human gate becomes a rubber stamp | Small tasks, one-screen summary, rejection notes feeding rework |
| Silent context truncation | Prompt size checked against configured context before every call |
| Inference contention on shared servers | Out of scope; team coordination |

## 12. Open items

None at this time.
