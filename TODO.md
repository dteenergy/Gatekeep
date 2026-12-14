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
- [ ] T005 SPEC.md criterion parser — AC-7 — depends: T001
- [ ] T006 TODO.md task parser — AC-8, AC-9 — depends: T005
- [ ] T007 Eligible task selection — AC-10, AC-11 — depends: T006
- [ ] T008 Instruction packet schema and validation — AC-29 — depends: T006
- [ ] T009 Review report schema and verdict rule — AC-41, AC-42 — depends: T002

## Phase2 — Engine (scripted fake models)

- [ ] T010 State machine with scripted fake models — AC-27, AC-28 — depends: T008, T009
- [ ] T011 Loop limits and no-progress detection — AC-30, AC-31, AC-32 — depends: T010
- [ ] T012 BLOCKED state and spec questions — AC-34, AC-35 — depends: T010
- [ ] T013 Test objections — AC-33 — depends: T012

## Phase3 — Tools, verifiers and git

- [ ] T014 Tool registry and role permissions — AC-19, AC-24, AC-26 — depends: T010
- [ ] T015 Path safety and contract write protection — AC-13, AC-25 — depends: T014
- [ ] T016 Test runner with evidence-only results — AC-36 — depends: T014
- [ ] T017 RED verification and test freeze — AC-37, AC-38 — depends: T016
- [ ] T018 GREEN verification — AC-39 — depends: T017
- [ ] T019 Evidence record — AC-40 — depends: T018
- [ ] T020 Review validation and finding routing — AC-43, AC-44, AC-45 — depends: T009, T019
- [ ] T021 Contract proposals — AC-14, AC-15, AC-16 — depends: T015
- [ ] T022 Task branches and worktrees — AC-46, AC-47, AC-48 — depends: T014
- [ ] T023 Commit rules and messages — AC-49, AC-50, AC-51 — depends: T022
- [ ] T024 TODO tick and MEMORY append — AC-52, AC-53, AC-54 — depends: T023
- [ ] T025 Fast-forward merge, no push — AC-55, AC-56 — depends: T023
- [ ] T026 Accept and reject sequences with audit artifacts — AC-57, AC-58 — depends: T024, T025

## Phase4 — Persistence, recovery and rebaseline

- [ ] T027 Atomic task state, journal, config snapshot — AC-5, AC-66 — depends: T010
- [ ] T028 Checkpoint refs — AC-67 — depends: T027, T022
- [ ] T029 Repo lock and interruption handling — AC-68, AC-69, AC-79 — depends: T027
- [ ] T030 Resume checks and step re-run — AC-70, AC-71 — depends: T028, T029
- [ ] T031 Override commands — AC-72, AC-73 — depends: T030
- [ ] T032 Rebaseline trigger, human commit, contract diff — AC-59, AC-60, AC-61 — depends: T030, T005
- [ ] T033 Impact report, selective unfreeze, superseded tasks — AC-62, AC-63, AC-64, AC-65 — depends: T032, T017
- [ ] T034 Kill-at-every-step recovery test — AC-74 — depends: T026, T031, T033

## Phase5 — Real model runner and prompts

- [ ] T035 OpenAI-compatible model client with retries — AC-18 — depends: T001
- [ ] T036 Prompt size guard — AC-17 — depends: T035
- [ ] T037 Agent runner tool loop and trace — AC-20, AC-21, AC-22, AC-23 — depends: T014, T036
- [ ] T038 Prompt assembly, context bundles, prompt files — AC-84, AC-85, AC-86, AC-87, AC-88 — depends: T037
- [ ] T039 Coordinator task consistency check — AC-12 — depends: T038, T007
- [ ] T040 End-to-end smoke run on a sample target repo — AC: none (integration check of all above with real models) — depends: T034, T039

## Phase6 — Projects and CLI

- [ ] T041 Project registry: add, list, remove, aliases — AC-76, AC-77 — depends: T004
- [ ] T042 Project relink by fingerprint — AC-78 — depends: T041
- [ ] T043 Active run limit per user — AC-80 — depends: T041, T029
- [ ] T044 CLI commands and gate summary — AC-81, AC-82, AC-83 — depends: T026, T031, T041

## Phase7 — Hardening

- [ ] T045 Invariant violation suite — AC-75 — depends: T034, T044
