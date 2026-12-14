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
