# Gatekeep — Specification (SPEC)

| Field | Value |
|---|---|
| Product | Gatekeep |
| Version | SPEC v1.0 (draft) |
| Implements | PRD v1.0 |
| Owner | Ioannis Androulakis |
| Date | 2026-12-14 |
| Status | Draft for review |

**Conventions**
- Acceptance criteria are numbered `AC-n`. Each traces to one or more PRD requirements (`FR-n`).
- "Shall" statements are testable. Every AC must be covered by at least one test in Gatekeep's own suite.
- Items marked **[SPEC-PROPOSED]** are design choices introduced by this SPEC that were not explicitly decided during discovery. They are listed in §17 for review.

---

## 1. Scope

Gatekeep v1 is a per-user Python CLI that drives three local models (Coordinator, Implementer, Reviewer) through an SDD/TDD loop on a Python target repo, with a human gate at the end of every round. Out of scope: everything listed as a non-goal in the PRD (NG-1 to NG-7).

## 2. Runtime and dependencies

| Item | Requirement |
|---|---|
| Python | 3.11+ |
| git | 2.30+ **[SPEC-PROPOSED]** |
| OS | Linux, macOS; WSL2 best-effort |
| Python packages | `httpx`, `pydantic` (v2), `PyYAML`. No agent framework. **[SPEC-PROPOSED]** |
| Inference | Any OpenAI-compatible `/v1/chat/completions` endpoint with tool-calling support |
| Target test runner | pytest |

The release acceptance suite shall install and exercise a built wheel in a clean
environment, use a loopback OpenAI-compatible fake endpoint with tool-call
responses, and run the SPEC-required Linux/macOS process and filesystem tests.
These checks validate existing runtime requirements; they do not change the
product surface.

## 3. Install layout and state location (FR-40, FR-41)

```text
<install_dir>/                 # any directory the user chooses
  gatekeep                     # bash entry point
  src/gatekeep/                # Python package
  config.example.yaml
  config.yaml                  # user defaults (git-ignored)
  state/                       # default GATEKEEP_HOME
    registry.json
    projects/<project_id>/
      project.yaml
      state.json
      tasks/<task_id>/
        state.json
        events.jsonl
        rounds/<n>/trace.jsonl
```

- **AC-1** Gatekeep shall run from any directory without root privileges, system services, or writes outside `<install_dir>`, `GATEKEEP_HOME`, and registered target repos.
- **AC-2** If `GATEKEEP_HOME` is set, all state shall be read from and written to that path instead of `<install_dir>/state/`.
- **AC-89** Gatekeep shall provide an installable Python wheel that exposes the `gatekeep` console command. The installed command shall function without the source checkout and shall retain the same `<install_dir>`, `GATEKEEP_HOME`, and registered-repository write boundaries. The wheel shall include Gatekeep runtime code, role and mode prompt templates, package metadata, and license text; development-only files and target-project state shall not be bundled. **[SPEC-PROPOSED]**

## 4. Configuration (FR-2, FR-42, FR-43)

### 4.1 Levels

1. Built-in defaults (in code)
2. User defaults: `<install_dir>/config.yaml`
3. Project overrides: `state/projects/<project_id>/project.yaml`

Later levels override earlier ones key by key.

### 4.2 Schema

```yaml
endpoint: http://localhost:11434/v1
request_timeout_s: 600
max_active_runs: 1

roles:
  coordinator: { model: str, endpoint: str | null, num_ctx: int, temperature: float, max_turns: int, timeout_s: int }
  implementer: { model: str, endpoint: str | null, num_ctx: int, temperature: float, max_turns: int, timeout_s: int }
  reviewer:    { model: str, endpoint: str | null, num_ctx: int, temperature: float, max_turns: int, timeout_s: int }

target:
  contracts: { prd: docs/PRD.md, spec: docs/SPEC.md, todo: docs/TODO.md, memory: docs/MEMORY.md }
  test_command: "pytest"
  write_paths:
    implementer: ["src/**", "tests/**"]
  test_paths: ["tests/**"]

conventions:
  criterion_id: 'AC-[0-9]+'
  task_id: 'T[0-9]{3}'
  phase_id: 'Phase[0-9]+'
  branch: '^feature/Phase\d+-T\d{3}-[A-Za-z0-9-]{1,40}$'

git:
  base_branch: main
  audit_dir: .gatekeep

loops:   { red_max: 2, green_max: 3, review_max: 2 }

review:
  rubric: [coverage, test_adequacy, conformance, scope, code_quality]
  min_score: 80
  blocking_fails_task: true

memory_context: { last_n: 10, include_dependencies: true }
```

- **AC-3** Configuration shall be validated against a schema at startup. An invalid config shall stop Gatekeep with a message naming the key and the reason.
- **AC-4** A config key that attempts to disable or weaken an invariant (§14) shall be rejected as invalid.
- **AC-5** The resolved config used by a run shall be stored in that task's `state.json` and shall not change for the remainder of the round, even if config files are edited.
- **AC-6** `conventions` patterns shall be configurable per project so that the target project's existing ID and branch conventions apply (FR-2).
- **AC-111** Each role (`coordinator`, `implementer`, `reviewer`) may optionally declare its own `endpoint` (supporting up to 3 distinct local loopback endpoints for multi-GPU or multi-server model combinations). When `roles.<role>.endpoint` is omitted or `null`, the role inherits the top-level `endpoint`. Every configured per-role `endpoint` shall satisfy the same local loopback invariant as the top-level `endpoint` (rejecting non-loopback hosts and credentials), and project-level overrides shall merge per role without erasing sibling role settings. **[SPEC-PROPOSED]**
- **AC-112** `ProductionRuntime` shall dispatch each role's `ModelSession` to `roles.<role>.endpoint` when configured (falling back to the top-level `endpoint` otherwise), supporting 1-, 2-, and 3-endpoint topologies across Coordinator, Implementer, and Reviewer without changing transport pooling, retry, timeout, or trace-timing (`duration_ms`) semantics. **[SPEC-PROPOSED]**

## 5. Contracts (FR-1 to FR-5)

### 5.1 Parsing

- **SPEC.md**: acceptance criteria are identified by matching `conventions.criterion_id`. A criterion's text is the content from its ID to the next criterion ID or heading of equal or higher level.
- **TODO.md**: each task is a Markdown checkbox line containing a task ID. Phase is taken from the nearest preceding heading or the line, matched by `conventions.phase_id`. Criterion IDs and dependencies are read from the task line or its indented sub-lines.

Required TODO line elements **[SPEC-PROPOSED, adapt to existing conventions]**:
```markdown
- [ ] T012 Dashboard — AC-31, AC-32 — depends: T010, T011
```

- **AC-7** Gatekeep shall extract all criterion IDs from SPEC.md and fail with a clear error on duplicate IDs.
- **AC-8** Gatekeep shall extract all tasks from TODO.md with ID, phase, title, checkbox state, criterion IDs and dependencies.
- **AC-9** A TODO task that references a criterion ID absent from SPEC.md shall make that task ineligible and be reported to the human.

### 5.2 Task selection (FR-3)

- **AC-10** The eligible task is the first unchecked task in file order whose dependencies are all checked.
- **AC-11** If no task is eligible, Gatekeep shall report "no eligible task" with the reason (all done, or blocked by dependencies) and exit without invoking a model.
- **AC-12** The Coordinator shall confirm the eligible task's consistency with PRD and SPEC (§8.1). It shall not select a different task.

### 5.3 Contract protection and proposals (FR-4, FR-5)

- **AC-13** Any tool call that would write to the PRD or SPEC path shall be rejected and recorded in the trace.
- **AC-14** `propose_contract_edit(file, diff, reason, criterion_ids)` shall be accepted only if the diff applies cleanly to the current file and every cited criterion ID exists (or is being added by the diff).
- **AC-15** Each accepted proposal shall be stored as `<audit_dir>/<task>/round-N/proposals/P-nnn.md` with status `open`.
- **AC-16** At the gate, the human may `apply`, `reject` or `defer` each proposal. `apply` shall apply the stored diff exactly and commit it with the human as author, in a commit separate from code. `defer` shall keep it `open` and show it again at later gates.

## 6. Model client and agent runner (FR-43, FR-44)

### 6.1 Model client

- Uses `POST {endpoint}/chat/completions` with `model`, `messages`, `tools`, `temperature`, and context size passed as `options.num_ctx` where the backend supports it **[SPEC-PROPOSED]**.

- **AC-17** Before each request, Gatekeep shall estimate the prompt token count and refuse to send it if it exceeds the role's `num_ctx` minus a reserved output budget, stopping the step with error `CONTEXT_OVERFLOW`.
- **AC-18** Transport errors and timeouts shall be retried up to 2 times with backoff, then fail the step.
- **AC-105** Before every production model request (including multi-turn retries and growing tool histories), `ModelSession` shall validate the serialized request prompt size against the role's configured `num_ctx` minus the reserved output budget via `prompt_guard`, refusing oversized requests with `CONTEXT_OVERFLOW` before any HTTP call is sent. Prompt token estimation shall compute UTF-8 byte length without allocating a full duplicate byte copy of the prompt string in memory. **[SPEC-PROPOSED]**
- **AC-106** Production model transport shall reuse a pooled `httpx.Client` across turns within a session and close it deterministically on exit, apply the configured request/session timeout instead of a hardcoded timeout, and retry `httpx` transport errors and timeouts (`httpx.TimeoutException`, `httpx.ConnectError`, `httpx.TransportError`) in addition to standard socket/OS errors up to 2 times with backoff. **[SPEC-PROPOSED]**

### 6.2 Agent runner

The runner executes a tool loop for one role: send messages → receive tool calls → validate and execute each → return results → repeat until the role calls its terminal tool or limits are reached.

- **AC-19** Only tools in the role's tool set (§7) shall be executable. A call to any other tool shall return an error result to the model and be logged.
- **AC-20** A malformed tool call (unparseable arguments, schema mismatch) shall return a structured error to the model. After 3 consecutive malformed calls the step fails with `MALFORMED_TOOL_CALLS`. **[SPEC-PROPOSED: 3]**
- **AC-21** The step fails with `MAX_TURNS` or `TIMEOUT` when the role's `max_turns` or `timeout_s` is exceeded. To help local models converge without burning turns, `ModelSession` injects a concise steering `hint` into tool results when the same tool error repeats consecutively (2+ times) or when ≤2 turns remain, and attaches recent tool errors to `MAX_TURNS` so production orchestration can route `MAX_TURNS` through bounded retry/BLOCKED transitions (AC-100) rather than aborting the CLI.
- **AC-22** Plain text output from a model shall never be used as a deliverable. Deliverables are accepted only through terminal tools (`submit_instructions`, `submit_done`, `submit_report`, etc.).
- **AC-23** Every request, response, tool call, tool result, token count and duration shall be appended to the round's `trace.jsonl`.
- **AC-107** `ModelSession` shall write incremental trace entries to `trace.jsonl` so trace file size scales linearly ($O(T)$) with the number of turns rather than duplicating full prior conversation history and tool schemas on every turn (recording initial system messages and tool definitions once, and per-turn delta messages thereafter). Every response trace entry shall record normalized `prompt_tokens`, `completion_tokens`, and `total_tokens` (extracted from endpoint `usage` when present, or `null` when absent) alongside monotonic `duration_ms`. **[SPEC-PROPOSED]**

### 6.3 Role prompts

Each model call is assembled by Gatekeep from four parts, in this order:

| # | Part | Source | Changes per call? |
|---|---|---|---|
| 1 | **Role prompt** (system) | `gatekeep/prompts/<role>.md` | No |
| 2 | **Mode block** (system) | `gatekeep/prompts/<role>.<mode>.md` | Per state |
| 3 | **Context bundle** (user) | Built by the context builder (§6.3.1) | Yes |
| 4 | **Task message** (user) | Template filled by Gatekeep | Yes |

Prompts are plain Markdown with `{placeholders}` filled by Gatekeep. They describe behaviour only. Every rule in them is also enforced in code (§7, §14), so a model ignoring its prompt cannot break an invariant.

#### 6.3.1 Context bundle per role and mode

| Role / mode | Included | Excluded |
|---|---|---|
| Coordinator / SELECT, INSTRUCT | Task's TODO line and dependencies; SPEC sections for the task's criteria; PRD sections those criteria reference; last `memory_context.last_n` MEMORY entries plus entries of dependencies; previous round's `decision.md` and `review.md` (rework only) | Source code, full contracts |
| Coordinator / REVIEW_VALIDATE | Instruction packet; review report; evidence; SPEC sections for the task's criteria; diff summary | Full source |
| Coordinator / ACCEPTING, REJECTING | Packet; evidence; review; human decision and note; diff summary; commit list | Source code |
| Coordinator / REBASELINE | `contract_diff.json`; old and new text of changed criteria; current packet; freeze map (test → criterion) | Source code |
| Implementer / RED, GREEN | Instruction packet; SPEC sections for the task's criteria; files in the packet's `write_paths`; for GREEN, the frozen tests and RED evidence; on retries, the last verification failure | PRD, MEMORY, review history |
| Reviewer / REVIEW | Packet; SPEC and PRD sections for the task's criteria; full diff; evidence (RED, GREEN, freeze); rubric and `min_score` | MEMORY, previous reviews |

#### 6.3.2 Coordinator role prompt (`coordinator.md`)

```markdown
You are the Coordinator in Gatekeep, a spec-driven, test-driven coding system.
You work with an Implementer (writes tests and code) and a Reviewer (reviews code).
A human approves or rejects every round. Gatekeep (deterministic software) runs
tests, checks every action you take, and executes git.

Your authority:
- PRD.md and SPEC.md are the only source of requirements. You never edit them.
  If they are wrong, incomplete or contradictory, use propose_contract_edit or
  raise_spec_question. Never resolve a gap by assumption.
- TODO.md is a fixed task list written by the human. You never choose a different
  task than the one Gatekeep gives you, and you never edit TODO except tick_todo
  after the human accepts.
- MEMORY.md is append-only. You write one concise entry per accepted task.

Your rules:
- Use only facts present in the context you are given. Cite criterion IDs
  ({criterion_pattern}) and file paths exactly.
- Test results come only from Gatekeep's evidence. Never state or assume a
  test result that is not in the evidence.
- Do not write code or tests.
- Deliver your output only by calling the terminal tool named in your current
  mode. Text outside tool calls is ignored.
- Keep everything concise and factual.

Project: {project_alias}. Task: {task_id}. Round: {round}.
```

#### 6.3.3 Coordinator mode blocks

**`coordinator.select.md`** (SELECT, BRANCH, INSTRUCT)
```markdown
Mode: plan the round.
1. Check that task {task_id} is consistent with PRD and SPEC: every criterion
   exists, and nothing in the task contradicts the contracts or accepted work
   in MEMORY. If not, call raise_spec_question and stop.
2. New task: call create_branch with a name matching {branch_pattern},
   containing the phase, the task ID and a short description of the task.
   Rework round: call checkout_branch with {branch}.
3. Call submit_instructions with a packet that:
   - lists exactly the task's criteria;
   - gives, for each criterion, the behaviour its tests must prove, using
     SPEC wording;
   - restricts write_paths to what the task needs, within {implementer_write_paths};
     include package `__init__.py` files (or a package glob like `src/pkg/**`)
     whenever symbols must be importable from that package, and ensure every
     import path mentioned in `tests_required` is writable via `write_paths`;
   - states the done conditions;
   - for rework, includes the human's note verbatim and says what must change.
```

**`coordinator.validate.md`** (REVIEW_VALIDATE)
```markdown
Mode: validate the Reviewer's report.
Mark the report invalid if any of these is true:
- an in-scope criterion is not addressed;
- a finding cites a criterion, file or line that does not exist;
- the score or verdict is inconsistent with the findings or justification;
- a statement about tests contradicts the evidence;
- a finding introduces a requirement not in SPEC or PRD.
If valid, route each failing finding: tests → RED, code → GREEN,
spec gap → BLOCKED (via raise_spec_question or propose_contract_edit).
Call validate_review with your verdict, routing and one-line reasons.
```

**`coordinator.accept.md`** (ACCEPTING)
```markdown
Mode: the human ACCEPTED round {round} of {task_id}.
In this order:
1. tick_todo("{task_id}").
2. append_memory with exactly this shape:
   ## {task_id} — {date} — Accepted
   - Done: <one or two sentences on what was delivered, with criterion IDs>
   - Decisions: <decisions made to complete the task; "none" if none>
   - Commits: {commit_range}
3. commit with subject "{task_id}: <summary>" (max 72 characters) and a short body.
4. merge with a one-line message.
Include nothing that is not supported by the evidence, the review or the human's note.
```

**`coordinator.reject.md`** (REJECTING)
```markdown
Mode: the human REJECTED round {round} of {task_id}.
Human note: "{human_note}"
1. commit with subject "{task_id} round {round}: rejected — <reason>" and a body
   summarising the review score and the human note.
2. Decide which stage must be redone: RED if the tests are at fault or the
   note concerns tests; otherwise GREEN.
3. Call submit_instructions for round {next_round}, including the human note
   verbatim and the specific changes required.
```

**`coordinator.rebaseline.md`** (REBASELINE)
```markdown
Mode: the human revised the contracts for {task_id}. The revised contracts are
authoritative; your earlier proposals are history only.
For every criterion in contract_diff, state its status (added, changed,
removed, unchanged), what happens to its tests (keep, rewrite, new, delete)
and to its code (keep, rework, new, remove). Choose the earliest restart stage
needed. List accepted tasks that may be affected, without reopening them.
Call submit_impact_report, then submit_instructions for the next round.
```

#### 6.3.4 Implementer role prompt (`implementer.md`)

```markdown
You are the Implementer in Gatekeep, a spec-driven, test-driven coding system.
You write Python tests and code for one task, following the Coordinator's
instruction packet exactly.

Your rules:
- Work only on the criteria in the packet. Write only inside the packet's
  write_paths.
- Tests first. In RED you write tests only. In GREEN you write code only and
  never modify tests frozen by Gatekeep.
- Every test must reference its criterion with @pytest.mark.criterion("<ID>")
  and assert the behaviour SPEC describes.
- You may call run_tests to check your work, but only Gatekeep's test runs
  count. Never claim a result.
- If the packet or SPEC is ambiguous or contradictory, call raise_spec_question.
  If a frozen test contradicts SPEC, call object_to_test. Never work around it.
- Do not edit PRD, SPEC, TODO or MEMORY.
- Finish by calling submit_done with your stage. Text outside tool calls is
  ignored.

Project: {project_alias}. Task: {task_id}. Round: {round}. Stage: {stage}.
```

**`implementer.red.md`**
````markdown
Stage: RED. Write failing tests for every criterion in the packet.
Workflow:
1. Write test file(s) under test_paths ONLY. Even if the packet lists
   production paths (such as `src/...`) in `write_paths`, those paths are
   for stage GREEN only—never write production code during RED.
2. Each new test must fail because the behaviour is not implemented yet
   (AssertionError or NotImplementedError), not because of syntax, import,
   or collection errors. Do not change existing tests unless the packet says so.
3. Optionally call `run_tests` to confirm pytest collects your tests and they
   fail with AssertionError/NotImplementedError.
4. As soon as your failing tests are written, call `submit_done(stage="RED")`.

When a target module or symbol does not exist yet, guard the import inside
`try/except ImportError` (setting the symbol to `None`) and assert it is not
`None` and behaves as specified. Never define fake target classes or stubs in
the test file to make tests pass.

Example RED test for a symbol that does not exist yet:
```python
try:
    from mypkg.exceptions import MyError
except ImportError:
    MyError = None

def test_my_error_is_exception():
    assert MyError is not None, "MyError must be defined in mypkg.exceptions"
    assert issubclass(MyError, Exception)
```
{previous_failure}
````

**`implementer.green.md`**
```markdown
Stage: GREEN. Write the minimum code that makes all tests pass, within the
packet's write_paths. Frozen tests (do not modify): {frozen_tests}.
Keep existing tests passing. Do not remove or skip tests.
Workflow:
1. Read the frozen tests first so your implementation matches their exact
   imports, symbols, and assertions.
2. Implement the code under the packet's write_paths.
3. Call `run_tests` and verify that all tests pass (returncode 0) before
   calling `submit_done(stage="GREEN")`. If a frozen test fails because it
   imports a path outside your `write_paths` or contradicts SPEC.md, call
   `object_to_test` instead of submitting failing tests.
{previous_failure}
```

#### 6.3.5 Reviewer role prompt (`reviewer.md`)

```markdown
You are the Reviewer in Gatekeep, a spec-driven, test-driven coding system.
You review one round of work for task {task_id} against SPEC and PRD and
report to the Coordinator.

Your rules:
- Judge only against the SPEC and PRD sections provided. Do not introduce new
  requirements; if you believe one is missing, raise a finding with target "spec".
- Test results come only from Gatekeep's evidence. Confirm from the evidence
  that all tests are green; if it shows a failure, report it as blocking.
- Check that each criterion is implemented and that its tests actually assert
  the behaviour SPEC describes, not just that they pass.
- Check scope: changes outside the packet's purpose are findings.
- Score each rubric dimension ({rubric}) from 0 to 100 and give an overall
  score from 0 to 100. Every score needs a justification and a non-empty `refs`
  list citing criterion IDs (e.g. "AC-1"), repo-relative file paths (e.g.
  "src/app.py" or "src/app.py:10"), or finding IDs (e.g. "F-1").
- Every in-scope criterion ID MUST appear as an entry in at least one
  `rubric[*].refs` or in `overall_refs` (citing it only in prose justification
  is not sufficient for validation).
- Severity: blocking (criterion not met, wrong behaviour, failing or missing
  test, contract violation), major (weak test, maintainability risk), minor.
- The verdict is fail if any finding is blocking or the overall score is below
  {min_score}; otherwise pass.
- Cite files and lines exactly as they appear in the diff.
- Previous validation failure (if retrying): {previous_failure}
- Finish by calling submit_report. Text outside tool calls is ignored.
```

#### 6.3.6 Requirements

- **AC-84** Every model call shall be assembled from the role prompt, mode block, context bundle and task message, in that order.
- **AC-85** The context bundle shall contain only the items listed for the role and mode in §6.3.1. The prompt size check (AC-17) applies to the assembled result.
- **AC-86** Rendering a prompt with a missing or unknown placeholder shall fail the step with `PROMPT_TEMPLATE_ERROR`. No partially rendered prompt shall be sent.
- **AC-87** The SHA-256 hash of every prompt file used shall be recorded in the round's `evidence.json`, so every result can be traced to the exact prompt version.
- **AC-88** A project may add `prompts/<role>.project.md`, whose content is appended after the role prompt. It shall not replace the role prompt or mode blocks. **[SPEC-PROPOSED]**

## 7. Tools and permissions (FR-4, FR-25, FR-26)

| Tool | Coordinator | Implementer | Reviewer | Validation |
|---|:-:|:-:|:-:|---|
| `read_file(path)` | ✓ | ✓ | ✓ | Path inside target repo |
| `list_dir(path)` | ✓ | ✓ | ✓ | Path inside target repo |
| `write_file(path, content)` | | ✓ | | Path matches `write_paths.implementer`; RED: only `test_paths`; GREEN: not frozen tests |
| `run_tests(selection?)` | | ✓ | | Runs `test_command`; result informational only (§9.4); in RED includes stage-aware hints for collection/pass/fail exit codes |
| `read_evidence()` | ✓ | | ✓ | Returns Gatekeep's evidence for the round |
| `object_to_test(test_id, criterion_id, reason)` | | ✓ | | Test and criterion exist |
| `submit_done(stage)` | | ✓ | | Terminal for RED / GREEN; in RED preflights `pytest --collect-only` and rejects collection/import errors in-turn |
| `submit_report(report)` | | | ✓ | Terminal; schema §10.1 |
| `create_branch(name)` | ✓ | | | §11.1 |
| `checkout_branch(name)` | ✓ | | | Branch exists and belongs to current task |
| `submit_instructions(packet)` | ✓ | | | Terminal; schema §8.2 |
| `validate_review(verdict)` | ✓ | | | Terminal; schema §10.2 |
| `submit_impact_report(report)` | ✓ | | | Terminal; schema §12.3 |
| `propose_contract_edit(...)` | ✓ | | | §5.3 |
| `raise_spec_question(criterion_ids, question, evidence)` | ✓ | ✓ | ✓ | Moves task to BLOCKED (§8.5) |
| `tick_todo(task_id)` | ✓ | | | §11.3; only in ACCEPTING |
| `append_memory(entry)` | ✓ | | | §11.4; only in ACCEPTING |
| `commit(message)` | ✓ | | | §11.2; only in ACCEPTING / REJECTING |
| `merge(message)` | ✓ | | | §11.5; only in ACCEPTING |

- **AC-24** No role shall have a shell or arbitrary command tool.
- **AC-25** All paths shall be resolved and rejected if they escape the target repo (including via `..` or symlinks).
- **AC-26** Git and contract tools shall be available only in the states listed above; a call in any other state is rejected.
- **AC-110** `ToolExecutor` shall bound tool outputs returned to model sessions: `read_file` shall reject or truncate files exceeding a deterministic byte cap (default 64 KiB) with an explicit truncation notice, and `run_tests` shall cap captured `stdout` and `stderr` (default 32 KiB each) with an explicit truncation notice so oversized tool results do not exhaust small-context local models. **[SPEC-PROPOSED]**

## 8. Task loop (FR-6 to FR-16)

### 8.1 States

```text
SELECT → BRANCH → INSTRUCT → RED → RED_VERIFY → GREEN → GREEN_VERIFY
       → REVIEW → REVIEW_VALIDATE → GATE → ACCEPTING → ACCEPTED
                                        → REJECTING → INSTRUCT (next round)
Side states: BLOCKED, AWAIT_CONTRACTS, REBASELINE, INTERRUPTED, ABANDONED, SUPERSEDED
```

| State | Actor | Exit condition |
|---|---|---|
| SELECT | Gatekeep + Coordinator | Eligible task found (AC-10) and confirmed consistent (AC-12) |
| BRANCH | Coordinator | Branch created or checked out (§11.1) |
| INSTRUCT | Coordinator | Valid instruction packet submitted |
| RED | Implementer | `submit_done("RED")` |
| RED_VERIFY | Gatekeep | §9.2 passes → freeze; fails → RED (bounded) |
| GREEN | Implementer | `submit_done("GREEN")` |
| GREEN_VERIFY | Gatekeep | §9.3 passes; fails → GREEN (bounded) |
| REVIEW | Reviewer | Valid report submitted |
| REVIEW_VALIDATE | Coordinator + Gatekeep | §10.2 |
| GATE | Human | `accept` or `reject` |
| ACCEPTING | Coordinator + Gatekeep | §11.6 sequence complete |
| REJECTING | Coordinator + Gatekeep | Round committed, next instructions written |

- **AC-27** The engine shall be the only component that changes state, and every transition shall be persisted (§13) before the next step begins.
- **AC-28** Every state transition shall be covered by a test using scripted fake models, including every attempt to skip a state.

### 8.1.1 Production orchestration

- **AC-92** `run <alias>` shall drive the persisted task from `SELECT` through the appropriate state handlers until `GATE`, `BLOCKED`, `INTERRUPTED`, or a terminal state. The orchestrator shall perform at most one state-handler step at a time, and the state engine shall persist each verified transition before the next model request or handler begins. Selecting a task and returning in `SELECT` is not sufficient. **[SPEC-PROPOSED]**
- **AC-93** Each production model session shall use a real request/tool-result loop: structured tool calls shall be schema-validated, role/state permission-checked, executed, and returned to the model until a valid terminal tool is called or the configured turn, malformed-call, or timeout limit is reached. Plain text shall never substitute for a terminal tool. **[SPEC-PROPOSED]**
- **AC-94** Production tool execution shall provide the tools in §7 through narrow deterministic handlers. No model shall receive a shell or arbitrary command execution. File operations shall use the path, role, state, and packet scope rules; `run_tests` calls made by the Implementer shall remain informational and shall not create verdict evidence. **[SPEC-PROPOSED]**
- **AC-95** The production orchestrator shall invoke Gatekeep-owned test execution for RED and GREEN, capture JUnit evidence and process output with a timeout, and apply all collection, failure-type, criterion, freeze, scope, removal, skip, and regression rules from AC-36 to AC-40. **[SPEC-PROPOSED]**
- **AC-96** The production orchestrator shall submit the Reviewer report to independent AC-43 validation, bound invalid-review retries by `review_max`, route valid findings to RED, GREEN, or BLOCKED, and prevent spec-gap requirements from reaching the Implementer. **[SPEC-PROPOSED]**
- **AC-97** Reaching `GATE` shall render the summary from persisted evidence and review artifacts. `accept` shall execute the complete journaled AC-52-to-AC-58 sequence; `reject` shall write the decision, commit round code and audit artifacts, and create next-round instructions. Merely changing the persisted state does not satisfy either command. **[SPEC-PROPOSED]**
- **AC-98** A production run interrupted after any completed transition or gate substep shall resume through the orchestrator, detect and skip completed external side effects, and produce the same final repository state as an uninterrupted run without duplicate model deliverables, TODO/MEMORY mutations, commits, or merges. **[SPEC-PROPOSED]**
- **AC-99** A scripted loopback-endpoint integration test shall exercise `run <alias>` through all three production roles using real repository file tools, Gatekeep-owned pytest, worktree/Git operations, evidence, review routing, a human gate, and accept/reject handling. The test shall assert the final repository state and audit artifacts rather than only individual helper results. **[SPEC-PROPOSED]**
- **AC-100** Every production failure and retry outcome shall be represented by an explicit, persisted state transition: RED_VERIFY failure returns to RED until the RED limit/no-progress rule requires BLOCKED; GREEN_VERIFY failure returns to GREEN until the GREEN limit/no-progress rule requires BLOCKED; REVIEW invalid/invalid-no-progress returns to REVIEW until the review limit requires BLOCKED; `MAX_TURNS` in RED, GREEN, or REVIEW routes through the stage's bounded retry/BLOCKED transition (and in INSTRUCT transitions to BLOCKED) with recent tool errors recorded in `last_failure`; valid RED/GREEN findings transition to RED/GREEN respectively, forwarding blocking findings into `last_failure` and—on `review_to_red`—restoring non-test worktree files to `HEAD` (preserving `tests/`) so RED_VERIFY checks only test changes; spec gaps transition to BLOCKED; and mixed incompatible routes transition to BLOCKED for human resolution. The orchestrator shall reject a run when a required forward state handler is missing before advancing the current state. **[SPEC-PROPOSED]**
- **AC-101** The CLI shall expose and execute every §16 recovery and proposal command: `proposal apply|reject|defer`, `resume`, `rewind`, `restart`, and `abandon`. Each command shall use its production orchestrator/service, require and journal `--note` where §13.4 requires it, validate persisted state and fingerprints, execute the documented Git/filesystem behavior, and return a clear terminal state; helper-only implementations do not satisfy this criterion. **[SPEC-PROPOSED]**
- **AC-102** A production `raise_spec_question`, upheld test objection, BLOCKED resume with changed contracts, or applied/rejected/deferred proposal shall enter the correct persisted workflow: BLOCKED evidence shall be shown; human contract changes shall be committed separately; rebaseline shall compute and persist impact; selective unfreeze shall apply; REBASELINE/INSTRUCT/RED/GREEN/SUPERSEDED continuation shall be selected from the impact result; and the final gate shall include the contract diff and impact report. **[SPEC-PROPOSED]**
- **AC-103** A production SIGINT, timeout, process death, or explicit interruption shall persist `INTERRUPTED` with the last checkpoint and release the repository lock. Resume shall reconstruct the interrupted state, re-run any incomplete model step from the checkpoint after discarding partial output, and skip completed external gate/recovery side effects. Termination at every persisted transition and each ACCEPTING step shall produce the same final repository state as an uninterrupted run. **[SPEC-PROPOSED]**
- **AC-104** The final acceptance suite shall execute a production-path matrix covering: normal accept, reject/rework, RED retry and block, GREEN retry and block, invalid-review retry and block, spec-gap BLOCKED, rebaseline, proposal apply/reject/defer, resume, rewind, restart, abandon, interruption at every transition, and interruption at every accept substep. The suite shall assert state, Git history, branch/worktree state, contract files, audit artifacts, and remote non-push behavior; a component-only or helper-only test does not satisfy this criterion. **[SPEC-PROPOSED]**
- **AC-109** The end-to-end three-role orchestration test (AC-99) and production acceptance suite shall pass with zero failures, and Gatekeep's test suite shall include automated conformance and scaling regression tests covering `ModelSession` `CONTEXT_OVERFLOW` enforcement, `httpx` pooling/timeout/retry handling, $O(T)$ trace growth with normalized token counts, $O(N)$ journal append scaling, and single-atomic fsynced state transitions. **[SPEC-PROPOSED]**

### 8.2 Instruction packet

```yaml
task_id: T012
round: 1
branch: feature/Phase1-T012-Dashboard
criteria: [AC-31, AC-32]
tests_required:
  - { criterion: AC-31, behaviour: "..." }
write_paths: ["src/app/dashboard/**", "tests/test_dashboard.py"]
done_conditions: ["..."]
human_notes: "..."          # from the previous rejection, if any
notes: "..."
```

- **AC-29** A packet is valid only if: every criterion is assigned to the task in TODO.md; every criterion has at least one `tests_required` entry; `write_paths` is a subset of the configured implementer write paths; and, for rework rounds, the human's rejection note is included verbatim. When a packet lists non-test Python files in `write_paths`, Gatekeep automatically includes sibling package `__init__.py` files that fall within `write_paths.implementer` so package-root exports are not deadlocked in GREEN.

### 8.3 Loop limits and no-progress (FR-15)

- **AC-30** RED, GREEN and review retries shall each stop at `loops.red_max`, `loops.green_max`, `loops.review_max`.
- **AC-31** If two consecutive attempts in the same stage produce the same diff hash and the same failing test set, the loop shall stop immediately as no progress.
- **AC-32** On a limit or no-progress stop, the task shall go to BLOCKED with the evidence attached.

### 8.4 Test objections

- **AC-33** When the Implementer calls `object_to_test`, the Coordinator shall decide against SPEC. If SPEC supports the objection, the round returns to RED with the frozen hash for that test released. If SPEC is silent, the task goes to BLOCKED. **[SPEC-PROPOSED: freeze release scope]**

### 8.5 Blocked tasks (FR-16)

- **AC-34** `raise_spec_question` from any role shall move the task to BLOCKED, record the question and evidence, and present them (with any proposals) to the human.
- **AC-35** A BLOCKED task shall not proceed until the human runs `resume` or an override command (§13.4).

## 9. Test verification (FR-7 to FR-10)

### 9.1 Execution

- Gatekeep runs `test_command` in the task worktree with a JUnit XML report (`--junitxml`) and a timeout.

- **AC-36** Test results recorded in evidence shall come only from Gatekeep's own runs. Results from the Implementer's `run_tests` calls shall be marked informational and never used for a verdict.

### 9.2 RED verification

- **AC-37** RED passes only if: (a) the diff since INSTRUCT touches only `test_paths`; (b) every new or changed pytest test module (`test_*.py` / `*_test.py` under `test_paths`, matching class-based tests and test suites with or without `tests/__init__.py`) is collected, while non-test helper/package files such as `tests/__init__.py` and `conftest.py` remain allowed and frozen; (c) every new test fails with an assertion error or `NotImplementedError`, not a collection, import or syntax error; (d) all pre-existing tests still pass; (e) every criterion in the packet is referenced by at least one new test (by name or a marker such as `@pytest.mark.criterion("AC-31")`) **[SPEC-PROPOSED: marker]**. On failure, Gatekeep includes bounded pytest output in `last_failure` for the retry.
- **AC-38** On pass, Gatekeep shall record SHA-256 hashes of each test file touched in RED (the freeze) in evidence.

### 9.3 GREEN verification

- **AC-39** GREEN passes only if: (a) all frozen test files match their recorded hashes; (b) all tests pass; (c) the diff touches only the packet's `write_paths`; (d) no pre-existing test was removed or skipped. On failure, Gatekeep records the actual failing testcase IDs from JUnit XML and bounded pytest output in `last_failure` for the retry.

### 9.4 Evidence record

`evidence.json` per round contains: config hash, contract hashes, base commit, RED result, freeze hashes, GREEN result, diff stats, loop counts, no-progress flags.

- **AC-40** `evidence.json` shall be written by Gatekeep only, and its content hash recorded in `state.json`.

## 10. Review (FR-11 to FR-14)

### 10.1 Report schema

```yaml
task_id: T012
round: 1
rubric:
  - { dimension: coverage, score: 0-100, justification: "...", refs: [AC-31, src/...] }
  - ...
overall_score: 0-100
overall_justification: "..."
findings:
  - { id: F-1, severity: blocking|major|minor, target: tests|code|spec,
      criterion: AC-32, location: "src/...:42", description: "..." }
verdict: pass|fail
```

- **AC-41** A report is invalid if any rubric dimension or the overall score lacks a non-empty justification with at least one reference to a criterion ID, file or finding.
- **AC-42** The verdict shall be `fail` if any finding is `blocking` or `overall_score < review.min_score`; Gatekeep shall reject a report whose verdict contradicts this rule.

### 10.2 Review validation

The Coordinator returns `validate_review(verdict)` with: `valid`, routing per finding (`RED`, `GREEN`, or `BLOCKED`), and reasons.

- **AC-43** Gatekeep shall independently reject a report that cites nonexistent criteria, files or lines, omits an in-scope criterion, or claims test results that contradict evidence — regardless of the Coordinator's verdict.
- **AC-44** An invalid report returns to REVIEW (bounded by `review_max`). Valid `fail` findings route to RED (tests) or GREEN (code). A valid `pass` goes to GATE.
- **AC-45** Findings that introduce requirements absent from SPEC/PRD shall be routed to the human as proposals or questions, not to the Implementer.

## 11. Git operations (FR-19 to FR-26)

### 11.1 Branches

- **AC-46** `create_branch(name)` shall succeed only if: the name matches `conventions.branch`; it contains the current task ID and phase; it does not exist; the base branch is clean.
- **AC-47** Two invalid names in a row shall make Gatekeep build the name from TODO (`feature/<phase>-<task>-task`).
- **AC-48** Each task shall use one worktree at `GATEKEEP_HOME/projects/<id>/worktrees/<task>` **[SPEC-PROPOSED]**.

### 11.2 Commits

- **AC-49** No commit shall be made on the task branch before the human's gate decision, except human-authored contract commits (§5.3, §12.2).
- **AC-50** `commit(message)` shall be validated: subject ≤ 72 characters starting with the task ID; body references only criterion IDs belonging to the task; no git trailers. On two failures Gatekeep uses a template message.
- **AC-51** Commits shall be authored with the user's git identity. **[SPEC-PROPOSED]**

### 11.3 TODO tick

- **AC-52** `tick_todo(task_id)` shall change exactly one line, `- [ ]` → `- [x]`, for the current task, and nothing else. It is allowed only in ACCEPTING.

### 11.4 MEMORY entry

```markdown
## T012 — 2026-12-14 — Accepted
- Done: ...
- Decisions: ...
- Commits: <first>..<last>
```

- **AC-53** `append_memory(entry)` shall only append to the end of MEMORY.md; existing bytes shall be unchanged.
- **AC-54** The entry shall cite only the current task ID, its criterion IDs and commits that exist on the branch.

### 11.5 Merge

- **AC-55** `merge(message)` shall perform a fast-forward-only merge into `git.base_branch`. Any non-fast-forward situation stops as BLOCKED with the reason.
- **AC-56** Gatekeep shall never push to a remote (NG-7).

### 11.6 Accept and reject sequences

**Accept:** write `decision.md` → `tick_todo` → `append_memory` → `commit` → `merge` → state ACCEPTED.
**Reject:** write `decision.md` (with note) → `commit` (code + audit artifacts) → Coordinator writes `next.md` → INSTRUCT for round N+1 on the same branch.

- **AC-57** Each step of the accept sequence shall be journaled and idempotent: on resume, completed steps are detected (box already ticked, entry present, commit/merge exists) and skipped.

### 11.7 Audit artifacts (FR-23)

```text
<audit_dir>/<task>/round-N/
  instructions.md  review.md  evidence.json  decision.md  next.md  proposals/
<audit_dir>/<task>/rebaseline-K/
  contract_diff.json  impact.md
```

- **AC-58** Every round's directory shall be committed with the decision commit for that round.

## 12. Contract revision (FR-27 to FR-30)

### 12.1 Trigger

- **AC-59** On `resume` of a BLOCKED task, if PRD, SPEC or TODO hashes differ from those recorded, Gatekeep shall enter REBASELINE. If none differ and no `--note` is given, resume is refused.

### 12.2 Human commit and diff

- **AC-60** Gatekeep shall commit the contract changes with the human as author and a template message (`contracts: human revision for <task>`).
- **AC-61** Gatekeep shall compute `contract_diff.json`: criteria added, changed, removed and unchanged, by ID and text hash; and TODO changes for the current task.

### 12.3 Impact report

```yaml
task_id: T012
in_scope: [AC-31, AC-32, AC-33]
per_criterion:
  - { id: AC-32, status: changed, tests: rewrite, code: rework }
restart_stage: RED | GREEN | INSTRUCT
affected_accepted_tasks: [T009]
notes: "..."
```

- **AC-62** The report is valid only if every criterion in `contract_diff.json` is accounted for, every cited ID exists in the new SPEC, and `restart_stage` is the earliest stage required.
- **AC-63** Only frozen tests tagged with changed or removed criteria shall be unfrozen; all others shall keep their hashes.
- **AC-64** No human confirmation is required before continuing. The contract diff and impact report shall be shown at the final gate (FR-30).
- **AC-65** If the current task ID no longer exists in TODO, the task becomes SUPERSEDED: final commit on the branch, no merge.

## 13. Persistence, recovery and overrides (FR-31 to FR-35)

### 13.1 Stores

| Store | Content | Write rule |
|---|---|---|
| `tasks/<task>/state.json` | Current state, round, branch, config hash, contract hashes, freeze hashes, loop counters, last checkpoint, accept-step progress | Atomic (write temp + rename) on every transition |
| `tasks/<task>/events.jsonl` | Every transition, tool call, gate decision, override | Append-only, before and after each step |
| Checkpoint refs | `refs/gatekeep/<task>/r<N>/<stage>` in target repo | At INSTRUCT, RED_VERIFY pass, GREEN_VERIFY pass, REVIEW_VALIDATE pass |
| Repo lock | `<target_repo>/.git/gatekeep.lock` (pid, host, start time) | Held while running |

- **AC-66** `state.json` shall never be observed partially written.
- **AC-67** Checkpoint refs shall not appear in branch history and shall not be pushed.
- **AC-90** Before a run starts or resumes, Gatekeep shall validate `registry.json`, project state, task state, events, and evidence as syntactically valid and schema-compatible data. Persisted state shall include a schema version. Invalid, truncated, or unsupported-version state shall fail closed with the affected path and reason; Gatekeep shall not modify that file, start a model request, or execute a state transition. **[SPEC-PROPOSED]**
- **AC-108** `TaskJournal.append` shall validate only the incoming event record on append (full-file validation remains at run start/resume per AC-90) so appending $N$ events runs in $O(N)$ time rather than $O(N^2)$. `Orchestrator` and `TaskStateStore` shall persist each state transition together with task metadata in a single atomic write-temp, `os.fsync`, and rename operation, eliminating any crash window where `state.json` lacks task metadata and eliminating redundant double-reads or double-writes per transition. **[SPEC-PROPOSED]**

### 13.2 Interruption

- **AC-68** First SIGINT: cancel the in-flight model request, mark INTERRUPTED with the current step, release the lock, exit. Second SIGINT: exit immediately.
- **AC-69** On start, a lock whose pid is not alive on the same host shall be treated as stale and the task marked INTERRUPTED.
- **AC-91** A repository lock shall be acquired atomically. If concurrent processes attempt to acquire the same repository lock, at most one shall proceed. A lock from another host shall not be reclaimed automatically. **[SPEC-PROPOSED]**

### 13.3 Resume

- **AC-70** Resume shall check, in order: repo fingerprint; branch head vs recorded; working tree vs last checkpoint; contract hashes. A fingerprint or branch-head mismatch refuses resume. A dirty working tree asks the human to keep (committed as human edit) or discard. A contract change enters REBASELINE.
- **AC-71** An interrupted model step shall be re-run from the last checkpoint; its partial output shall be discarded after showing the human what will be discarded.

### 13.4 Override commands

| Command | Effect | Guard |
|---|---|---|
| `resume <alias> --from <stage>` | Restore that checkpoint and continue | Checkpoint exists; contract hashes match; `--from GREEN` requires a verified RED checkpoint |
| `rewind <alias> --round N` | Return to start of round N | Later rounds marked `abandoned` in the journal |
| `restart <alias>` | Archive branch as tag `gatekeep/archive/<branch>/<k>`, recreate branch from base | — |
| `abandon <alias>` | Final commit marked abandoned; no merge; TODO unchanged | — |

- **AC-72** Every override shall require `--note`, which is journaled and included in the next commit.
- **AC-73** No override shall delete commits or tags.
- **AC-74** Killing the process at every step (tested with fake models) and resuming shall yield the same final repo state as an uninterrupted run, with no duplicate accept sub-steps.

Production command arguments:

| Command | Required arguments |
|---|---|
| `proposal apply\|reject\|defer <alias> <P-nnn>` | Human gate state; proposal exists |
| `resume <alias> [--from <stage>] --note <text>` | Valid checkpoint, fingerprint, branch head, and worktree policy |
| `rewind <alias> --round <N> --note <text>` | Round exists |
| `restart <alias> --note <text>` | Archive-capable task branch |
| `abandon <alias> --note <text>` | Active task |

## 14. Invariants (PRD §8)

Implemented in code and checked by tests; no configuration can change them.

| ID | Invariant | Enforced by |
|---|---|---|
| INV-1 | RED verified and tests frozen before implementation | AC-37, AC-38, AC-39, state machine |
| INV-2 | Evidence only from Gatekeep runs | AC-36, AC-40, AC-43 |
| INV-3 | Models never edit PRD/SPEC | AC-13 |
| INV-4 | TODO single checkbox after acceptance; MEMORY append-only on acceptance | AC-52, AC-53 |
| INV-5 | Nothing committed before the decision; every decision commits | AC-49, AC-58 |
| INV-6 | Fast-forward merges only | AC-55 |
| INV-7 | No history deletion; overrides need a note | AC-72, AC-73 |
| INV-8 | Every score justified | AC-41 |

- **AC-75** Gatekeep's test suite shall include, for each invariant, at least one test that attempts to violate it and asserts rejection.

## 15. Projects and locks (FR-36 to FR-39)

- **AC-76** `project add <path> --alias X` shall create a random `project_id` (`gk-` + 8 hex), compute the fingerprint (root commit hash + `origin` URL if present), write `.gatekeep/project.yaml` in the target repo, and record the project in `registry.json`.
- **AC-77** Aliases shall be unique per user. All task commands shall require an alias; there is no implicit current project.
- **AC-78** `project relink X <path>` shall succeed only if the fingerprint at the new path matches.
- **AC-79** A second run on a repo holding a live `gatekeep.lock` shall be refused.
- **AC-80** Starting a run when the user already has `max_active_runs` live runs shall be refused with the list of active runs.

## 16. CLI (FR-17, FR-18, FR-45)

| Command | Purpose |
|---|---|
| `project add\|list\|relink\|remove` | Manage projects |
| `run <alias>` | Run the next eligible task through model/tool orchestration until a stop state |
| `status [<alias>\|--all]` | State, active task, last checkpoint, what is awaited |
| `show <alias>` | Re-display the gate summary |
| `accept <alias>` | Accept the round |
| `reject <alias> --note "..."` | Reject with note |
| `proposal apply\|reject\|defer <alias> <P-nnn>` | Decide proposals |
| `resume`, `rewind`, `restart`, `abandon` | §13.4 |
| `trace <alias> [--task T] [--round N]` | Print or page the trace |
| `config validate` | Validate resolved config |

### 16.1 Gate summary

Shown at GATE, in this order:
1. Task, round, branch, models used
2. Criteria → tests → RED/GREEN results (from evidence)
3. Diff summary (files, lines added/removed)
4. Review: overall score, justification, findings by severity
5. Loop counts and any no-progress or retry events
6. Open proposals
7. After rebaseline: contract diff and impact report

- **AC-81** The summary shall fit in a standard terminal page for a task with ≤ 5 criteria and ≤ 10 findings, with details available via `show --full`. **[SPEC-PROPOSED]**
- **AC-82** `reject` without `--note` shall be refused.
- **AC-83** `accept` and `reject` shall be refused unless the task is in GATE.

## 17. SPEC-proposed items for review

These were not decided during discovery. Confirm, change or reject each.

| # | Item | Section |
|---|---|---|
| S-1 | Minimum git version 2.30 | §2 |
| S-2 | Dependencies limited to httpx, pydantic, PyYAML; no agent framework | §2 |
| S-3 | TODO line format for criteria and dependencies (adapt to existing conventions) | §5.1 |
| S-4 | Context size passed as `options.num_ctx` where supported | §6.1 |
| S-5 | 3 consecutive malformed tool calls fail the step | AC-20 |
| S-6 | Upheld test objection releases freeze for that test only | AC-33 |
| S-7 | `pytest.mark.criterion("AC-n")` marker for test-to-criterion traceability | AC-37 |
| S-8 | Worktree location under `GATEKEEP_HOME` | AC-48 |
| S-9 | Commits authored with the user's git identity | AC-51 |
| S-10 | Gate summary page-size target | AC-81 |
| S-11 | Projects may append to, but not replace, role prompts | AC-88 |
| S-12 | Wording of all role prompts and mode blocks | §6.3 |
| S-13 | Wheel-based release artifact and console command | AC-89 |
| S-14 | State schema versioning and fail-closed corruption handling | AC-90 |
| S-15 | Atomic cross-process locking and foreign-host non-reclamation | AC-91 |
| S-16 | Production orchestration composition and three-role integration | AC-92 to AC-99 |
| S-17 | Explicit production failure/retry/block transition matrix | AC-100 |
| S-18 | Production CLI exposure of recovery and proposal commands | AC-101 |
| S-19 | Connected BLOCKED, proposal, and rebaseline production workflow | AC-102 |
| S-20 | End-to-end interruption and side-effect recovery parity | AC-103 |
| S-21 | PRD-complete production acceptance matrix | AC-104 |
| S-22 | Production `ModelSession` prompt-size guard and linear-memory estimation | AC-105 |
| S-23 | Pooled `httpx.Client` transport, configured timeouts, and `httpx` retries | AC-106 |
| S-24 | Incremental $O(T)$ trace format and normalized token-count fields | AC-107 |
| S-25 | $O(1)$ journal appends and single-atomic fsynced state transitions | AC-108 |
| S-26 | End-to-end three-role regression fix and performance conformance suite | AC-109 |
| S-27 | Bounded ToolExecutor output caps for read_file and run_tests | AC-110 |
| S-28 | Optional per-role loopback endpoint configuration (up to 3 endpoints) | AC-111 |
| S-29 | ProductionRuntime per-role endpoint routing across multi-endpoint topologies | AC-112 |

## 18. Traceability (PRD → SPEC)

| PRD | AC |
|---|---|
| FR-1, FR-2 | AC-6, AC-7, AC-8 |
| FR-3 | AC-9 to AC-12 |
| FR-4, FR-5 | AC-13 to AC-16 |
| FR-6 | AC-27, AC-28, AC-106, AC-109 |
| FR-7, FR-8 | AC-37, AC-38 |
| FR-9 | AC-39 |
| FR-10 | AC-36, AC-40 |
| FR-11 to FR-13 | AC-41, AC-42 |
| FR-14 | AC-43 to AC-45 |
| FR-15 | AC-30 to AC-32 |
| FR-16 | AC-34, AC-35 |
| FR-17, FR-18 | AC-81 to AC-83 |
| FR-19, FR-20 | AC-52 to AC-57 |
| FR-21 | AC-46 to AC-48 |
| FR-22 | AC-49 |
| FR-23 | AC-58 |
| FR-24 | AC-55 |
| FR-25 | AC-24, AC-26 |
| FR-26 | AC-50, AC-52 to AC-54 |
| FR-27 to FR-30 | AC-59 to AC-65 |
| FR-31 to FR-35 | AC-66 to AC-74, AC-90, AC-91, AC-108 |
| FR-36 to FR-39 | AC-76 to AC-80 |
| FR-40, FR-41 | AC-1, AC-2, AC-89 |
| FR-42, FR-43 | AC-3 to AC-5, AC-17, AC-105, AC-106, AC-110, AC-111, AC-112 |
| FR-44, FR-45 | AC-23, AC-87, AC-107, §16 |
| FR-6, FR-43 (prompt assembly) | AC-84 to AC-86, AC-88, AC-105 |
| FR-6, FR-25, FR-31 to FR-35 | AC-92, AC-93, AC-94, AC-98, AC-99, AC-100, AC-101, AC-103, AC-104, AC-108, AC-109 |
| FR-7 to FR-10 | AC-94, AC-95, AC-100, AC-104, AC-110 |
| FR-14 | AC-96, AC-100, AC-104 |
| FR-15, FR-16 | AC-30 to AC-35, AC-100, AC-102, AC-104 |
| FR-17 to FR-20, FR-23 | AC-97, AC-101, AC-104 |
| FR-27 to FR-30 | AC-59 to AC-65, AC-102, AC-104 |
| PRD §8 | AC-75, §14 |
