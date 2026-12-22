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
