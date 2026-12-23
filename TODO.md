# Gatekeep — TODO

Implements SPEC v1.0. One task = one branch = one accept/reject decision.
Line format: `- [ ] T### Title — AC list — depends: T###`. Only the checkbox changes, after acceptance.

## Phase0 — Project setup

- [x] T001 Repository scaffold — AC: none (scaffolding) — depends: none
  - pyproject.toml with uv, package layout, `gatekeep` bash entry point, pytest config, `criterion` marker registered, `conftest.py`, `config.example.yaml`.

## Phase1 — Configuration and contracts

- [x] T002 Config schema and layered loader — AC-3, AC-6 — depends: T001
- [x] T003 Reject config that weakens invariants — AC-4 — depends: T002
- [x] T004 Install layout and GATEKEEP_HOME — AC-1, AC-2 — depends: T002
- [x] T005 SPEC.md criterion parser — AC-7 — depends: T001
- [x] T006 TODO.md task parser — AC-8, AC-9 — depends: T005
- [x] T007 Eligible task selection — AC-10, AC-11 — depends: T006
- [x] T008 Instruction packet schema and validation — AC-29 — depends: T006
- [x] T009 Review report schema and verdict rule — AC-41, AC-42 — depends: T002

## Phase2 — Engine (scripted fake models)

- [x] T010 State machine with scripted fake models — AC-27, AC-28 — depends: T008, T009
- [x] T011 Loop limits and no-progress detection — AC-30, AC-31, AC-32 — depends: T010
- [x] T012 BLOCKED state and spec questions — AC-34, AC-35 — depends: T010
- [x] T013 Test objections — AC-33 — depends: T012

## Phase3 — Tools, verifiers and git

- [x] T014 Tool registry and role permissions — AC-19, AC-24, AC-26 — depends: T010
- [x] T015 Path safety and contract write protection — AC-13, AC-25 — depends: T014
- [x] T016 Test runner with evidence-only results — AC-36 — depends: T014
- [x] T017 RED verification and test freeze — AC-37, AC-38 — depends: T016
- [x] T018 GREEN verification — AC-39 — depends: T017
- [x] T019 Evidence record — AC-40 — depends: T018
- [x] T020 Review validation and finding routing — AC-43, AC-44, AC-45 — depends: T009, T019
- [x] T021 Contract proposals — AC-14, AC-15, AC-16 — depends: T015
- [x] T022 Task branches and worktrees — AC-46, AC-47, AC-48 — depends: T014
- [x] T023 Commit rules and messages — AC-49, AC-50, AC-51 — depends: T022
- [x] T024 TODO tick and MEMORY append — AC-52, AC-53, AC-54 — depends: T023
- [x] T025 Fast-forward merge, no push — AC-55, AC-56 — depends: T023
- [x] T026 Accept and reject sequences with audit artifacts — AC-57, AC-58 — depends: T024, T025

## Phase4 — Persistence, recovery and rebaseline

- [x] T027 Atomic task state, journal, config snapshot — AC-5, AC-66 — depends: T010
- [x] T028 Checkpoint refs — AC-67 — depends: T027, T022
- [x] T029 Repo lock and interruption handling — AC-68, AC-69, AC-79 — depends: T027
- [x] T030 Resume checks and step re-run — AC-70, AC-71 — depends: T028, T029
- [x] T031 Override commands — AC-72, AC-73 — depends: T030
- [x] T032 Rebaseline trigger, human commit, contract diff — AC-59, AC-60, AC-61 — depends: T030, T005
- [x] T033 Impact report, selective unfreeze, superseded tasks — AC-62, AC-63, AC-64, AC-65 — depends: T032, T017
- [x] T034 Kill-at-every-step recovery test — AC-74 — depends: T026, T031, T033

## Phase5 — Real model runner and prompts

- [x] T035 OpenAI-compatible model client with retries — AC-18 — depends: T001
- [x] T036 Prompt size guard — AC-17 — depends: T035
- [x] T037 Agent runner tool loop and trace — AC-20, AC-21, AC-22, AC-23 — depends: T014, T036
- [x] T038 Prompt assembly, context bundles, prompt files — AC-84, AC-85, AC-86, AC-87, AC-88 — depends: T037
- [x] T039 Coordinator task consistency check — AC-12 — depends: T038, T007
- [x] T040 End-to-end smoke run on a sample target repo — AC: none (integration check of all above with real models) — depends: T034, T039

## Phase6 — Projects and CLI

- [x] T041 Project registry: add, list, remove, aliases — AC-76, AC-77 — depends: T004
- [x] T042 Project relink by fingerprint — AC-78 — depends: T041
- [x] T043 Active run limit per user — AC-80 — depends: T041, T029
- [x] T044 CLI commands and gate summary — AC-81, AC-82, AC-83 — depends: T026, T031, T041

## Phase7 — Hardening

- [x] T045 Invariant violation suite — AC-75 — depends: T034, T044
- [x] T046 Installable wheel and console entry point — AC-89 — depends: T038, T044
- [x] T047 Schema-versioned persisted-state validation — AC-90 — depends: T027, T041
- [x] T048 Atomic repository lock acquisition — AC-91 — depends: T029
- [x] T049 Clean-wheel and release acceptance smoke suite — AC-1, AC-2, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-68, AC-69, AC-70, AC-71, AC-72, AC-73, AC-74, AC-89, AC-90, AC-91 — depends: T046, T047, T048

## Phase8 — Orchestration integration

- [x] T050 Production tool executor — AC-94 — depends: T014, T015, T037
- [x] T051 Model session request/tool-result loop — AC-93 — depends: T035, T037, T038, T050
- [x] T052 Deterministic task orchestrator and state handlers — AC-92 — depends: T010, T027, T039, T051
- [x] T053 Branch, worktree, lock, and checkpoint orchestration — AC-92 — depends: T022, T028, T029, T052
- [x] T054 Gatekeep-owned RED execution and evidence — AC-95 — depends: T016, T017, T019, T052
- [x] T055 GREEN verification and review evidence — AC-95 — depends: T018, T019, T054
- [x] T056 Reviewer and Coordinator review-routing orchestration — AC-96 — depends: T020, T051, T055
- [x] T057 Gate summary and accept/reject transaction — AC-97 — depends: T024, T025, T026, T044, T056
- [x] T058 Production resume, overrides, and crash recovery — AC-98 — depends: T030, T031, T034, T057
- [x] T059 Proposal and rebaseline orchestration — AC-96, AC-97, AC-98 — depends: T021, T032, T033, T058
- [x] T060 Three-role end-to-end integration test — AC-99 — depends: T053, T055, T056, T057, T058, T059

## Phase9 — PRD completion

- [x] T061 Failure transitions and bounded retry orchestration — AC-100 — depends: T011, T052, T054, T055, T056
- [x] T062 Production recovery and proposal CLI commands — AC-101 — depends: T030, T031, T041, T058, T059
- [x] T063 Connected BLOCKED, objection, proposal, and rebaseline workflow — AC-102 — depends: T012, T013, T021, T033, T059, T061
- [x] T064 Interruption and side-effect recovery parity — AC-103 — depends: T029, T057, T058, T062
- [x] T065 PRD-complete production acceptance matrix — AC-104 — depends: T061, T062, T063, T064

## Phase10 — Performance, durability, and runtime conformance

- [x] T066 Wire prompt-size guard into ModelSession and eliminate duplicate byte allocation — AC-17, AC-105 — depends: T036, T051
- [x] T067 Pooled httpx transport, configured timeouts, and httpx retry handling — AC-18, AC-106 — depends: T035, T051
- [x] T068 Linear-growth incremental traces and normalized token-count fields — AC-23, AC-107 — depends: T037, T051
- [x] T069 O(1) journal appends and single-atomic fsynced state transitions — AC-66, AC-90, AC-108 — depends: T027, T047, T052
- [x] T070 Fix end-to-end three-role orchestration regression and add performance conformance tests — AC-99, AC-105, AC-106, AC-107, AC-108, AC-109 — depends: T060, T065, T066, T067, T068, T069
- [x] T071 Wire persisted review_attempt, previous_failure, real loop_counts, and prompt_hashes into ProductionRuntime — AC-30, AC-40, AC-44, AC-87, AC-96, AC-97, AC-100 — depends: T061, T070
- [x] T072 Bound ToolExecutor read_file and run_tests output sizes with truncation notices — AC-94, AC-110 — depends: T053, T070

## Phase11 — User-configurable model-GPU combinations (per-role endpoints)

- [x] T073 Add optional per-role loopback endpoint configuration and validation (up to 3 endpoints) — AC-111 — depends: T072
- [x] T074 Route ProductionRuntime role sessions to per-role endpoints and add multi-endpoint integration tests — AC-112 — depends: T073
- [x] T075 Document multi-GPU and multi-endpoint configurations in config.example.yaml, MANUAL.md, and README.md — AC-111, AC-112 — depends: T074
