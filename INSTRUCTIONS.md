## INSTRUCTIONS.md: Engineering & AI Standards

This document defines the immutable rules of engagement for developing Gatekeep. It governs both the architectural design of the software and the collaborative workflow between the developer and the AI assistant. PRD.md and SPEC.md define *what* Gatekeep does; this document defines *how* it is built.

### 1. Development Workflow & AI Collaboration
- **CLI-Exclusive Execution:** All development, testing, and execution must occur directly via the Command Line Interface (CLI). Workflows tailored for Graphical IDEs (like Jupyter Notebooks or VS Code integrated runners) are strictly prohibited.
- **Spec-Driven Development (SDD):** SPEC.md is the ultimate source of truth. Every change must trace to an acceptance criterion (`AC-n`) in SPEC.md, which traces to a PRD requirement (`FR-n`). If a needed behaviour is not in SPEC.md, stop and raise it; do not implement it.
- **Strict Test-Driven Development (TDD):** Tests strictly dictate implementation. For every task, pytest tests must be written and executed _before_ any core implementation logic is authored.
- Enforce RED-GREEN-Refactor cycle, with tests written first
- Every test must reference the criterion it verifies with `@pytest.mark.criterion("AC-n")`.
- FORBIDDEN: Implementation before test, skipping RED phase
- FORBIDDEN: Changing the tests simply in order to pass. All changes to tests should reflect either a change in requirements or an error identified in the test.
- FORBIDDEN: Simplifying the problem to pass the test.
- **The "Ping-Pong" Protocol:**
- Define task (from TODO.md, with its AC IDs).
- AI writes the failing test.
- Developer executes via CLI and provides feedback.
- AI writes the minimum implementation to pass.
- Refactor and document.
- Developer accepts or rejects the task.

### 1.1 RED → GREEN → Refactor (enforced)
#### RED
- Write tests only. No implementation code, except minimal stubs that raise `NotImplementedError` when a test cannot be collected without them.
- Every test references its criterion with `@pytest.mark.criterion("AC-n")`. Every AC of the task has at least one test.
- Run the tests with `uv run pytest`. The new tests must fail with assertion errors or `NotImplementedError`, not with syntax, import or collection errors. All pre-existing tests must still pass.
- **Stop and report:** the tests written, which AC each covers, and the pytest output. Wait for me to say "green".

#### GREEN
- Write the minimum implementation that makes the tests pass.
- From the moment I approve RED, the task's tests are **frozen**. Do not modify, delete or skip them. If you believe a test is wrong, stop, explain why with reference to SPEC.md, and wait for my decision.
- Run the full suite with `uv run pytest`. Everything must pass.

#### Refactor
- Improve structure without changing behaviour. The full suite must still pass.
- Then check against INSTRUCTIONS.md §2–§3: type hints, Google-style docstrings, pathlib, context managers, Pydantic or dataclasses, no print debugging.

#### Forbidden
- Implementation before tests, or skipping RED.
- Changing tests to make them pass.
- Simplifying the problem to pass a test.
- Work outside the current task's ACs: no gold-plating, no "while I was here" changes.

### 2. Core Design Principles
- **Single Responsibility Principle (SRP):** One module, one class, one job. If a class's purpose cannot be described without using the word "and," it must be split. (e.g., keep test verification separate from test execution, and git validation separate from git execution).
- **Defensive Programming (Fail-Fast):** Validate inputs immediately. Use custom exceptions for validation errors. Do not swallow exceptions; propagate them up or handle them explicitly.
- **Encapsulation & Abstraction:** Hide internal state. Expose behavior, not data. Protect internal mechanisms from arbitrary modification. Only the engine changes task state (AC-27).
- **Extensibility (Open/Closed):** Code should be open for extension but closed for modification. Use strategy patterns, interfaces, and composition over deep inheritance chains or monolithic if/else blocks.
- **Simplicity (KISS, DRY, YAGNI):** Prefer simple solutions. Extract common logic to maintain a single source of truth. Do not build abstractions for hypothetical future needs (e.g., non-Python targets, server mode, hardware planning are out of scope).
- **Evaluation of Effectiveness:** Before creating code, brainstorm 5 different approaches to solve the problem and sort them by their probable effectiveness. Then choose the best approach and implement it.

### 3. Language & Environmental Standards

#### Python Ecosystem Mandates
- **Python version:** 3.11+.
- **Cross-Platform Portability:** String concatenation for paths is prohibited. pathlib must be used for all file system interactions. Code must run on Linux and macOS.
- **Type Safety:** Strict type hints are mandatory for all function signatures and class properties.
- **Docstrings:** Use google style docstrings on each function you are writing.
- **Data Structures:** Use dataclasses (or Pydantic models) for immutable data passing. Pydantic models are mandatory for config, instruction packets, review reports, impact reports and evidence (schemas in SPEC.md).
- **Resource Management:** Context managers (with statements) are mandatory for file I/O, locks and subprocesses to ensure automatic cleanup.
- **Interface Design:** Use the abc module to define clear abstract base classes for swappable components (model client, test runner, git backend, state store).
- **Script execution:** use uv run to execute Python scripts and commands.
- **Code testing:** use pytest for testing your code.
* **Test fixtures:** Collect pytest fixtures in a conftest.py file to avoid duplication.
- **Logging:** Use logging to provide insight into failures. Don't use print for debugging. Don't use logging to hide stack traces if you are going to fail anyway. Prefer simpler packages for logging where possible such as loguru over native logging libraries. Logging is separate from the run trace (`trace.jsonl`), which is product behaviour defined in SPEC.md.

### 4. Workflow Context (Spec-Driven)
- **Context Reading:** Before writing code, always read the project's memory files, including the Project Requirements Document (PRD.md), specifications (SPEC.md), the active task list (TODO.md), and MEMORY.md.
- **Bounded Execution:** Only implement the specific, bounded task assigned to you. Do not engage in "gold-plating," scope creep, or attempting to solve problems outside the current requirement.

### 5. Domain Rules
- **Absolute Privacy:** Gatekeep must never call cloud model APIs. All LLM inference goes to a local OpenAI-compatible endpoint configured by the user.
- **Deterministic Engine:** The engine, verifiers, tool layer and git operations contain no LLM calls. Models act only through the permission-checked tools in SPEC §7.
- **Invariants in Code:** The invariants in SPEC §14 are enforced in code and must never be made configurable. Every invariant has a test that attempts to violate it.
- **No Model Shell Access:** No code path may give a model a shell or arbitrary command execution.
- **Models Never Edit Contracts:** No code path may let a model write PRD.md or SPEC.md.
- **Test Isolation:** Gatekeep's own test suite must not call a real model or the network. Use scripted fake models for engine and runner tests, and throwaway git repositories (via `tmp_path`) for git, verifier and persistence tests.
- **No Root, No Services:** Gatekeep must run from any directory under the user's account, with no writes outside the install directory, `GATEKEEP_HOME`, and registered target repos.

### 6. Package Management & Environment
- **No Monolithic Environments:** Monolithic environment managers (like Conda) and full-stack containerization (like Docker) are explicitly rejected. Gatekeep must run on bare metal under the user's account on Linux and macOS.
- **Python Dependency Management:** uv is the mandated package manager. Dependencies are declared in pyproject.toml, and execution occurs within a uv-managed virtual environment.
- **Minimal Dependencies:** Runtime dependencies are limited to those listed in SPEC §2 (plus loguru). Adding a dependency requires a SPEC change.

### 7. Task Completion & Memory Synchronization Policy

You must strictly follow the "Commit-Clear-Reload" cycle upon completing any discrete task from TODO.md:
- **Verify Completion:** Run the full test suite to verify the task is genuinely complete and passing. Do not rely on premature completion claims.
- **Human Acceptance:** The developer accepts or rejects the task. Nothing below happens before acceptance.
- **Annotate State:** Mark the task as completed in TODO.md by ticking its checkbox only. Do not edit any other text in TODO.md.
- **Log in MEMORY.md:** Append one concise entry; never edit earlier entries:
  ```markdown
  ## T012 — 2026-12-14 — Accepted
  - Done: <what was delivered, with AC IDs>
  - Decisions: <decisions or workarounds needed to complete it; "none" if none>
  - Commits: <first>..<last>
  ```
- **Rejected attempts** are not logged in MEMORY.md. The rejection note and what failed are recorded in the commit for that attempt on the task branch.
- **Prepare for Commit:** Generate a detailed, granular commit message summarizing the changes made.

### 8. Git Branching & Lifecycle Policy

You must strictly execute all development tasks inside dedicated feature branches. Never write code directly to the primary branch.

#### 1. Task Initialization

Before starting work on a task from TODO.md:
- **Command:** Checkout the primary stable branch, pull the latest changes, and create a new branch for the task.
- **Naming Convention:** feature/Phase[number]-T[task]-[short-description] (e.g., feature/Phase1-T012-Dashboard).
- A rework of a rejected task continues on the same branch.

#### 2. The Step-by-Step Execution Loop

For the task:
- **Implement & Test:** Write code to complete exactly _one_ task. Run the test suite to guarantee correctness.
- **Commit on Decision:** Commit after the developer's decision. Accepted: code, TODO tick and MEMORY entry. Rejected: code and the rejection note, then continue on the same branch.
- **Commit Naming:** Prefix the subject with the task ID (e.g., `T012: add review report schema validation`). Subject ≤ 72 characters.

#### 3. Task Completion & Merging

Once the task is accepted and committed:
- Review a full git diff against the primary branch to scan for unexpected structural code smells or dead code.
- Check out the primary branch and merge the task branch with a fast-forward merge. If fast-forward is not possible, stop and resolve manually.
- Pushing to the remote origin is done by the developer.
- Do not delete branches that contain rejected attempts until the task is merged; history is never rewritten.
