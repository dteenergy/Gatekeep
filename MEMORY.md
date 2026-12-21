# Gatekeep — MEMORY

Append-only log of accepted tasks. One entry per task, added only after human acceptance.
Existing entries are never edited. Rejected attempts are recorded in commits on the task branch, not here.

Contracts: PRD v1.0, SPEC v1.0, TODO (Phase0–Phase7, T001–T045), INSTRUCTIONS.md.

Entry format:

```markdown
## T### — YYYY-MM-DD — Accepted
- Done: <what was delivered, with AC IDs>
- Decisions: <decisions or workarounds needed to complete it; "none" if none>
- Commits: <first>..<last>
```

---

<!-- Entries start below this line. Newest last. -->

## T001 — 2026-12-14 — Accepted
- Done: Created the repository scaffold with uv, the Python package layout, pytest configuration and marker registration, the Bash launcher, and example configuration (scaffolding).
- Decisions: none
- Commits: T001: add repository scaffold

## T002 — 2026-12-14 — Accepted
- Done: Added Pydantic configuration schemas, YAML validation, deep layered loading, and project convention overrides (AC-3, AC-6).
- Decisions: none
- Commits: T002: add config schema and loader

## T003 — 2026-12-14 — Accepted
- Done: Rejected configuration that disables blocking failures, positive loop limits, or Implementer contract-file write access (AC-4).
- Decisions: none
- Commits: T003: reject invariant-weakened config

## T004 — 2026-12-14 — Accepted
- Done: Added install/state path resolution, GATEKEEP_HOME precedence, and allowed-write-root enforcement (AC-1, AC-2).
- Decisions: none
- Commits: T004: add install layout and state paths

## T005 — 2026-12-14 — Accepted
- Done: Added SPEC criterion extraction with configurable patterns, heading-aware boundaries, and duplicate/missing-file errors (AC-7).
- Decisions: Criterion text begins on the Markdown line containing the ID.
- Commits: T005: add SPEC criterion parser

## T006 — 2026-12-14 — Accepted
- Done: Added TODO task parsing for phase, checkbox state, criterion IDs, dependencies, custom patterns, sub-lines, and unknown-criterion ineligibility (AC-8, AC-9).
- Decisions: Indented sub-lines contribute criterion IDs to their nearest task.
- Commits: T006: add TODO task parser

## T007 — 2026-12-14 — Accepted
- Done: Added first-in-file eligible task selection with checked-dependency enforcement and all-done/blocked reasons (AC-10, AC-11).
- Decisions: none
- Commits: T007: add eligible task selection

## T008 — 2026-12-14 — Accepted
- Done: Added Pydantic instruction packets and AC-29 validation for task criteria, test coverage, write paths, and rework human notes.
- Decisions: none
- Commits: T008: add instruction packet validation

## T009 — 2026-12-14 — Accepted
- Done: Added Pydantic review report schemas and verdict validation for justified rubric scores, blocking findings, and minimum scores (AC-41, AC-42).
- Decisions: none
- Commits: T009: add review report validation

## T010 — 2026-12-15 — Accepted
- Done: Added the deterministic task state machine with scripted fake-model tests, skip rejection, and atomic transition persistence (AC-27, AC-28).
- Decisions: None beyond the explicit SPEC state graph and atomic temp-file rename.
- Commits: T010: add task state machine

## T011 — 2026-12-15 — Accepted
- Done: Added per-stage retry limits, consecutive diff/failure no-progress detection, and BLOCKED evidence mapping (AC-30, AC-31, AC-32).
- Decisions: Loop counters and no-progress history are tracked separately per stage.
- Commits: T011: add loop limits and no-progress detection

## T012 — 2026-12-15 — Accepted
- Done: Added spec-question BLOCKED deliverables for all roles and human-resume-only exit to AWAIT_CONTRACTS (AC-34, AC-35).
- Decisions: Persisted the BLOCKED question, source, criterion IDs, evidence, and proposals atomically in state.json.
- Commits: T012: add BLOCKED spec questions

## T013 — 2026-12-15 — Accepted
- Done: Added test-objection handling for upheld objections, silent-SPEC BLOCKED outcomes, and one-test freeze release (AC-33).
- Decisions: Only the objected frozen test is released; all other frozen tests remain unchanged.
- Commits: T013: add test objection handling

## T014 — 2026-12-15 — Accepted
- Done: Added role/state tool permissions, unknown-tool denial, and an explicit no-shell registry (AC-19, AC-24, AC-26).
- Decisions: Git and contract tools carry explicit state restrictions in addition to role permissions.
- Commits: T014: add tool registry and permissions

## T015 — 2026-12-15 — Accepted
- Done: Added repo-relative path resolution, symlink escape rejection, and PRD/SPEC contract-write tracing (AC-13, AC-25).
- Decisions: Internal symlinks remain allowed; escape paths are rejected and audited.
- Commits: T015: add path safety and contract protection

## T016 — 2026-12-15 — Accepted
- Done: Added evidence-only test result classification, JUnit requirements, timeout rejection, and informational Implementer-run marking (AC-36).
- Decisions: Only Gatekeep-owned, non-timed-out JUnit runs qualify for verdict evidence.
- Commits: T016: add evidence-only test runner

## T017+T018 — 2026-12-15 — Accepted
- Done: Added combined RED/GREEN verification with test-only RED scope, collection/failure/criterion checks, SHA-256 test freeze, green-suite scope, and removed/skipped-test rejection (AC-37, AC-38, AC-39).
- Decisions: This is an approved one-off combined task; one freeze map and scope matcher serve both phases.
- Commits: T017+T018: add RED and GREEN verification

## T019 — 2026-12-15 — Accepted
- Done: Added Gatekeep-owned evidence.json creation, required-field validation, atomic writes, and evidence content hash linkage in state.json (AC-40).
- Decisions: Evidence and state writes use temporary files plus rename for atomicity.
- Commits: T019: add evidence record

## T020 — 2026-12-15 — Accepted
- Done: Added independent review validation and finding routing for nonexistent/omitted/contradictory reports, RED/GREEN routes, and spec findings to BLOCKED (AC-43, AC-44, AC-45).
- Decisions: Invalid reports return to REVIEW up to the configured retry bound.
- Commits: T020: add review routing

## T021 — 2026-12-15 — Accepted
- Done: Added contract proposal validation, open audit storage, apply/reject/defer gate decisions, and separate human-author apply metadata (AC-14, AC-15, AC-16).
- Decisions: Proposals require unified-diff hunks and explicit criterion/added-criterion validation.
- Commits: T021: add contract proposals

## T022 — 2026-12-15 — Accepted
- Done: Added task branch validation, TODO-derived fallback naming, and GATEKEEP_HOME worktree layout (AC-46, AC-47, AC-48).
- Decisions: Two invalid Coordinator names trigger the TODO-derived fallback branch.
- Commits: T022: add task branches and worktrees

## T023 — 2026-12-15 — Accepted
- Done: Added commit timing, message, trailer, criterion, fallback, and user identity validation (AC-49, AC-50, AC-51).
- Decisions: Two failed commit-message validations use the template `T023: complete task T023`.
- Commits: T023: add commit rules

## T024 — 2026-12-15 — Accepted
- Done: Added ACCEPTING-only TODO ticking and append-only MEMORY validation for task, criterion, and commit references (AC-52, AC-53, AC-54).
- Decisions: TODO mutation changes exactly one matching checkbox; MEMORY existing bytes are preserved.
- Commits: T024: add acceptance records

## T025 — 2026-12-15 — Accepted
- Done: Added fast-forward-only merge decisions, conflict/non-FF BLOCKED errors, and no-push enforcement (AC-55, AC-56).
- Decisions: Push requests are ignored and recorded with `pushed=False`.
- Commits: T025: add fast-forward merge

## T026 — 2026-12-15 — Accepted
- Done: Added accept/reject sequence progress, idempotent resume behavior, and round audit-directory inclusion in decision commits (AC-57, AC-58).
- Decisions: Reject returns to INSTRUCT after audit commit and next-instructions creation.
- Commits: T026: add accept/reject sequences

## T027 — 2026-12-15 — Accepted
- Done: Added atomic task state replacement, append-only event journaling, and immutable resolved config snapshots (AC-5, AC-66).
- Decisions: State updates merge existing fields; config snapshots never change after first write.
- Commits: T027: add atomic persistence

## T028 — 2026-12-15 — Accepted
- Done: Added Gatekeep checkpoint refs for INSTRUCT, RED_VERIFY, GREEN_VERIFY, and REVIEW_VALIDATE, excluding branch history and remote pushes (AC-67).
- Decisions: Checkpoint refs use `refs/gatekeep/<task>/r<N>/<stage>` exactly.
- Commits: T028: add checkpoint refs

## T029 — 2026-12-15 — Accepted
- Done: Added live/stale repository lock handling, first/second SIGINT behavior, lock release, and active-run limit validation (AC-68, AC-69, AC-79).
- Decisions: Stale same-host locks are reclaimed as INTERRUPTED; active-run limit lists all active runs.
- Commits: T029: add repo lock and interruption handling

## T030 — 2026-12-16 — Accepted
- Done: Added ordered resume fingerprint/branch/working-tree/contract checks and interrupted-step rerun with partial-output discard (AC-70, AC-71).
- Decisions: Contract changes enter REBASELINE; dirty worktrees require keep/discard choice.
- Commits: T030: add resume checks

## T031 — 2026-12-16 — Accepted
- Done: Added override note requirements, resume/rewind/restart/abandon guards, and no-history-deletion enforcement (AC-72, AC-73).
- Decisions: Rewind marks later rounds abandoned; restart archives the branch before recreation.
- Commits: T031: add override commands

## T032 — 2026-12-16 — Accepted
- Done: Added rebaseline triggering, human-authored contract commit metadata, and criterion/TODO contract diffs with text hashes (AC-59, AC-60, AC-61).
- Decisions: Contract changes enter REBASELINE; unchanged contracts require an override note.
- Commits: T032: add rebaseline and contract diff

## T033 — 2026-12-16 — Accepted
- Done: Added impact reports, earliest-stage validation, changed/removed freeze release, no-confirm continuation, and SUPERSEDED no-merge handling (AC-62, AC-63, AC-64, AC-65).
- Decisions: Only frozen tests tagged with changed or removed criteria are unfrozen.
- Commits: T033: add impact and selective unfreeze

## T034 — 2026-12-16 — Accepted
- Done: Added kill-at-every-step recovery simulations for accept substeps and task states, with deduplicated accept resume (AC-74).
- Decisions: Recovered runs converge to the uninterrupted accepted final state.
- Commits: T034: add kill-at-every-step recovery test

## T035 — 2026-12-16 — Accepted
- Done: Added an OpenAI-compatible local chat-completions client with payload construction, num_ctx options, and 3-attempt timeout retry with backoff (AC-18).
- Decisions: Transport failures retry twice, then fail with a permanent model-client error.
- Commits: T035: add model client

## T036 — 2026-12-16 — Accepted
- Done: Added deterministic prompt token estimation and context overflow guards with reserved output budget subtraction (AC-17).
- Decisions: Used a conservative 4-character/4-byte estimate for prompt capacity checks.
- Commits: T036: add prompt size guard

## T037 — 2026-12-16 — Accepted
- Done: Added the bounded agent tool loop with malformed-call streak handling, turn/time failures, terminal-only deliverables, and JSONL tracing (AC-20, AC-21, AC-22, AC-23).
- Decisions: Plain text never becomes a deliverable; terminal tool calls alone end the loop.
- Commits: T037: add agent runner

## T038 — 2026-12-16 — Accepted
- Done: Added prompt assembly in four-part order, role/mode context bundles, placeholder/template safety, prompt SHA-256 hashes, and project prompt append behavior (AC-84, AC-85, AC-86, AC-87, AC-88).
- Decisions: Project prompt appends after the role prompt and never replaces mode blocks.
- Commits: T038: add prompt assembly

## T039 — 2026-12-16 — Accepted
- Done: Added Coordinator eligible-task consistency confirmation against SPEC, PRD, and accepted MEMORY while preserving the selected task (AC-12).
- Decisions: Missing/contradictory criteria and accepted-task conflicts stop selection.
- Commits: T039: add task consistency check

## T040 — 2026-12-16 — Accepted
- Done: Added an offline end-to-end smoke run across prompt assembly, fake local model POST, agent terminal deliverable, trace, and sample target repo (T040 integration check).
- Decisions: Smoke tests use scripted fake model responses only and never call a real model or network.
- Commits: T040: add end-to-end smoke run

## T041 — 2026-12-16 — Accepted
- Done: Added project registry add/list/remove operations, random `gk-` IDs, fingerprints, `.gatekeep/project.yaml`, unique aliases, and required task aliases (AC-76, AC-77).
- Decisions: Registry data is stored atomically in JSON.
- Commits: T041: add project registry

## T042 — 2026-12-16 — Accepted
- Done: Added project relink success for exact fingerprint matches and rejection for mismatches (AC-78).
- Decisions: Relink atomically updates the registry path and target `.gatekeep/project.yaml`.
- Commits: T042: add project relink

## T043 — 2026-12-16 — Accepted
- Done: Added active-run capacity checks, allowing starts below the limit and refusing at/above it with the live-run list (AC-80).
- Decisions: Active-run checks preserve the live-run list in the capacity result.
- Commits: T043: add active run limit

## T044 — 2026-12-16 — Accepted
- Done: Added gate-summary formatting and GATE-state accept/reject guards, including reject `--note` validation (AC-81, AC-82, AC-83).
- Decisions: Summary remains bounded to one standard terminal page with `show --full` as the detail hint.
- Commits: T044: add CLI gate summary

## T045 — 2026-12-16 — Accepted
- Done: Added violation-attempt tests for all eight invariants and aligned contract-write rejection with raising behavior (AC-75).
- Decisions: Contract-write violations raise `PathSafetyError`; trace recording remains the tool-layer responsibility.
- Commits: T045: add invariant violation suite

## T046 — 2026-12-17 — Accepted
- Done: Added the complete role and mode prompt templates to package data and verified wheel metadata, console installation, license inclusion, clean external execution, and exclusion of development/state files (AC-89).
- Decisions: none
- Commits: T046: add wheel packaging and prompt assets

## T047 — 2026-12-17 — Accepted
- Done: Added schema-versioned registry, project, task-state, event, evidence, and snapshot persistence with fail-closed validation, unsupported-version errors, and no-overwrite guarantees (AC-90).
- Decisions: Current persisted-state schema version is 1; invalid state is rejected before CLI run or model side effects.
- Commits: T047: add schema-versioned state validation

## T048 — 2026-12-17 — Accepted
- Done: Added atomic repository lock-file creation, same-host stale reclamation, foreign-host refusal, ownership-aware release, and real CLI run locking with multi-process contention tests (AC-91).
- Decisions: A short-lived non-blocking flock guard serializes lock-file inspection and stale reclamation; only the owner may release its matching record.
- Commits: T048: add atomic repository locks

## T049 — 2026-12-17 — Accepted
- Done: Added clean-wheel release acceptance for installed CLI state lifecycle, isolated GATEKEEP_HOME, localhost structured OpenAI tool calls, terminal-tool execution, and tracing (AC-1, AC-2, AC-18 to AC-23, AC-68 to AC-74, AC-89 to AC-91).
- Decisions: OpenAI responses may terminate with either text content or valid structured function tool calls; malformed calls are ignored by the client and never become deliverables.
- Commits: T049: add clean-wheel release acceptance

## T050 — 2026-12-18 — Accepted
- Done: Added the production permission-checked tool executor with repository-safe reads/listing, RED/GREEN write scope, frozen and contract write protection, informational test execution, evidence, terminal handoff, and deterministic specialized handlers (AC-94).
- Decisions: The executor validates role/state permissions itself and dispatches no arbitrary shell; later orchestrator tasks will provide state-specific Git, proposal, and gate handlers.
- Commits: T050: add production tool executor

## T051 — 2026-12-18 — Accepted
- Done: Added the production model request/tool-result loop with structured tool execution and feedback, terminal-only deliverables, trace records, turn/time/malformed bounds, and transport retry/backoff (AC-93, AC-18).
- Decisions: Denied, failed, and malformed tool calls are returned to the model as structured errors; only a valid terminal-tool execution ends the session.
- Commits: T051: add production model session loop

## T052 — 2026-12-18 — Accepted
- Done: Added deterministic state-driven orchestration, validated persisted-state reconstruction, one-handler-at-a-time transitions, stop-state handling, and task-metadata preservation through TaskEngine persistence (AC-92).
- Decisions: The orchestrator control plane is complete independently of concrete model/Git/test handlers; state-specific handlers will be supplied by subsequent Phase 8 tasks.
- Commits: T052: add deterministic task orchestration

## T053 — 2026-12-18 — Accepted
- Done: Added real task workspaces with validated branch creation, GATEKEEP_HOME worktrees, full-lifetime repository locks, checkpoint refs outside branch history, and BRANCH-state orchestration (AC-46, AC-48, AC-67, AC-91, AC-92).
- Decisions: Workspaces preserve branches, worktrees, and checkpoint refs after close; close releases only the owned matching repository lock.
- Commits: T053: add branch and checkpoint orchestration

## T054 — 2026-12-18 — Accepted
- Done: Added Gatekeep-owned RED pytest execution with JUnit, timeout enforcement, failure classification, scope and criterion verification, touched-test freeze hashes, and authoritative state-linked evidence support (AC-36, AC-37, AC-38, AC-40, AC-95).
- Decisions: RED evidence is created only by the production executor and all test-file hashes are calculated from the task worktree.
- Commits: T054: add Gatekeep-owned RED execution

## T055 — 2026-12-18 — Accepted
- Done: Added Gatekeep-owned GREEN pytest execution with JUnit, timeout enforcement, frozen-hash validation, scope checks, removed/skipped pre-existing test rejection, and authoritative evidence support (AC-39, AC-40, AC-95).
- Decisions: GREEN refuses missing frozen or pre-existing tests before considering the suite successful and treats only Gatekeep-owned passing runs as verdict evidence.
- Commits: T055: add Gatekeep-owned GREEN execution

## T056 — 2026-12-18 — Accepted
- Done: Added production review orchestration with independent validation, trusted score thresholds, bounded retries, deterministic RED/GREEN/BLOCKED routing, mixed-route blocking, and spec-gap isolation (AC-43, AC-44, AC-45, AC-96).
- Decisions: Conflicting RED and GREEN findings route to human review rather than choosing an implementation stage arbitrarily.
- Commits: T056: add production review orchestration

## T057 — 2026-12-18 — Accepted
- Done: Added persisted-artifact gate summaries and journaled accept/reject transactions with real TODO/MEMORY/audit mutations, validated commits, fast-forward merge, replay safety, and CLI execution (AC-52, AC-53, AC-57, AC-58, AC-81, AC-82, AC-83, AC-97).
- Decisions: Replayed accepted transactions inspect persisted final state and completed steps without repeating external side effects; reject next instructions are committed in a separate decision transaction commit.
- Commits: T057: add production gate transactions

## T058 — 2026-12-18 — Accepted
- Done: Added production recovery planning, persisted-step reconstruction, ordered fingerprint/branch/dirty/contract checks, journaled overrides, and idempotent ACCEPTING gate continuation without duplicate external effects (AC-70, AC-71, AC-72, AC-73, AC-74, AC-98).
- Decisions: Recovery trusts validated persisted completed steps and reuses a clean existing commit when resuming after TODO/MEMORY work has already been committed.
- Commits: T058: add production crash recovery

## T059 — 2026-12-18 — Accepted
- Done: Added production proposal status handling, human-authored contract commits, contract/TODO diffs, impact validation, selective test unfreeze, rebaseline restart state, and SUPERSEDED handling (AC-16, AC-59 to AC-65, AC-96 to AC-98).
- Decisions: Rebaseline artifacts remain separate from the human contract commit and are persisted for the final gate; only affected frozen-test criteria are released.
- Commits: T059: add proposal and rebaseline orchestration

## T060 — 2026-12-18 — Accepted
- Done: Wired the production runtime so CLI `run` drives Coordinator, Implementer RED, Gatekeep RED verification, Implementer GREEN, Gatekeep GREEN verification, Reviewer, independent review validation, and GATE, with persisted summary and real acceptance merge; added the three-role end-to-end test and updated user documentation (AC-92 to AC-99).
- Decisions: The runtime owns component composition and error translation while TaskEngine remains the sole state mutator; handler metadata is re-read before every persisted transition.
- Commits: T060: wire three-role end-to-end runtime

## T061 — 2026-12-21 — Accepted
- Done: Added explicit retry and BLOCKED transitions, required-handler preflight, runtime RED/GREEN/review failure routing, persisted loop counts/history, and no-progress evidence (AC-100).
- Decisions: Mixed or exhausted failure routes become BLOCKED with structured evidence; normal retries return only through explicit engine actions.
- Commits: T061: add failure transition orchestration

## T062 — 2026-12-21 — Accepted
- Done: Exposed production proposal, resume, rewind, restart, and abandon CLI commands with required notes, journaled outcomes, state updates, archived branch history, and real final commits (AC-101).
- Decisions: Recovery commands operate through one service over the registered project's persisted worktree/state and preserve branch history through tags rather than deletion.
- Commits: T062: add production recovery CLI commands

## T063 — 2026-12-21 — Accepted
- Done: Connected production spec-question BLOCKED handling, upheld/silent test objections, changed-contract rebaseline resume, selective unfreeze, proposal storage, and separate human contract commits (AC-33, AC-34, AC-35, AC-59 to AC-65, AC-102).
- Decisions: Model blocking tools persist human-visible deliverables and never edit contracts directly; proposal application is the only code path that commits human contract changes.
- Commits: T063: add connected blocked and rebaseline workflow

## T064 — 2026-12-21 — Accepted
- Done: Added production SIGINT interruption persistence, checkpoint/current-step capture, partial-output discard metadata, lock release, signal restoration, and interruption reconstruction across all runtime states (AC-68, AC-71, AC-74, AC-103).
- Decisions: The first and second SIGINT both request exit 130 in the testable controller; the first performs persisted interruption and cleanup, while the second avoids duplicating cleanup.
- Commits: T064: add production interruption recovery

## T065 — 2026-12-21 — Accepted
- Done: Added the PRD-complete production acceptance matrix and fixed `run` to resume persisted active tasks before fresh selection, closing the Phase 9 normal/recovery/command/interrupt acceptance surface (AC-104).
- Decisions: An existing nonterminal state belongs to the same project run and bypasses fresh task selection and per-user active-run refusal; terminal projects may start a new task.
- Commits: T065: complete PRD acceptance matrix

## T066 — 2026-12-21 — Accepted
- Done: Wired `validate_prompt_size` into `ModelSession.run` before every model turn (refusing oversized initial prompts and growing multi-turn histories with `CONTEXT_OVERFLOW` before HTTP dispatch) and replaced full-string UTF-8 encoding in `estimate_prompt_tokens` with an ASCII fast path plus chunked UTF-8 counting (AC-17, AC-105).
- Decisions: Default reserved output budget is `min(1024, max(0, num_ctx // 4))` when not explicitly supplied; overflow errors are traced and raised as `ModelSessionError` before any network call.
- Commits: T066: wire prompt-size guard into ModelSession and avoid full byte copy

## T067 — 2026-12-21 — Accepted
- Done: Added `HttpModelTransport` with pooled `httpx.Client` reuse and deterministic `close()`, wired configured `request_timeout_s`/role `timeout_s` into `ModelSession` and `ProductionRuntime` (removing the hardcoded 30s timeout), and expanded `send_chat` and `ModelSession._post_with_retries` to retry `httpx.TimeoutException`, `httpx.ConnectError`, and `httpx.TransportError` with backoff (AC-18, AC-106).
- Decisions: `ModelSession` owns and closes its `HttpModelTransport` in a `finally` block whenever no custom `post` callable is injected; `ProductionRuntime` passes `min(config.request_timeout_s, role_config.timeout_s)`.
- Commits: T067: add pooled httpx transport, configured timeouts, and httpx retries

## T068 — 2026-12-21 — Accepted
- Done: Changed `ModelSession` request tracing to write initial `messages` and `tools` on turn 1 and `delta_messages` only on subsequent turns for $O(T)$ trace growth, and added normalized `prompt_tokens`, `completion_tokens`, and `total_tokens` fields (integer or `null`) on every `response` trace entry alongside monotonic `duration_ms` (AC-23, AC-107).
- Decisions: Non-integer or boolean `usage` values normalize to `None` so trace schemas stay uniform even when local endpoints omit `usage`.
- Commits: T068: write incremental O(T) traces with normalized token counts

## T069 — 2026-12-21 — Accepted
- Done: Replaced per-append full-file JSONL re-parsing in `TaskJournal.append` with O(1) incoming-record validation and an unbuffered `O_APPEND` file descriptor; eliminated redundant double-reads in `validated_mapping`/`TaskStateStore.write`; and merged task metadata into `TaskEngine.advance`/`_persist` so `Orchestrator` persists each transition + metadata in a single atomic write-temp + `os.fsync` + rename operation (AC-66, AC-90, AC-108).
- Decisions: Full-file `events.jsonl` validation remains at run start/resume per AC-90 while `TaskJournal` validates only the incoming event on append; `ConfigSnapshot.write` also fsyncs before atomic replace.
- Commits: T069: make journal appends O(1) and state transitions single-atomic fsynced

## T070 — 2026-12-21 — Accepted
- Done: Fixed `test_run_drives_three_roles_to_gate_and_accepts` (AC-99) by adding `resolve_test_command` in `src/gatekeep/runtime.py` to fall back to `Path(sys.executable).parent` when a configured bare test executable (such as `pytest`) is not on `PATH`; added `tests/test_performance_conformance.py` covering AC-109 and verified the entire 430-test suite passes with zero failures (AC-99, AC-105 to AC-109).
- Decisions: `shutil.which` is checked first so an explicit `PATH` override still wins; fallback uses `Path(sys.executable).parent` without `.resolve()` so virtualenv symlinks stay inside the active venv's `bin/` directory.
- Commits: T070: resolve test_command from active Python bin and add AC-109 conformance tests

## T071 — 2026-12-21 — Accepted
- Done: Wired persisted `review_attempt` into `orchestrate_review` in `_review_validate_handler`, injected persisted `last_failure` into `{previous_failure}` and persisted `prompt.prompt_hashes` in `_model_session`, and recorded real `loop_counts`, `no_progress_flags`, and `prompt_hashes` in `evidence.json` and the GATE summary in `_persist_gate_fields` (AC-30, AC-40, AC-44, AC-87, AC-96, AC-97, AC-100).
- Decisions: Clean first-attempt passes normalize `loop_counts` to `>= 1` while preserving higher persisted retry counts; `last_failure` is serialized deterministically as sorted JSON into `{previous_failure}`.
- Commits: T071: wire persisted retry state, real loop_counts, and prompt_hashes into ProductionRuntime

## T072 — 2026-12-21 — Accepted
- Done: Bounded `ToolExecutor._read_file` to 64 KiB (`DEFAULT_MAX_READ_BYTES`) using bounded binary reads and UTF-8 boundary-safe truncation, and bounded `ToolExecutor._run_tests` `stdout` and `stderr` to 32 KiB each (`DEFAULT_MAX_TEST_OUTPUT_BYTES`) with explicit truncation notices; verified full 435-test suite passes (AC-94, AC-110).
- Decisions: Binary reads stop at `max_read_bytes + 1` so giant files are never loaded into memory, and strict UTF-8 decoding still rejects invalid binary files while cleanly trimming mid-codepoint truncation boundaries.
- Commits: T072: bound ToolExecutor read_file and run_tests outputs with truncation notices
