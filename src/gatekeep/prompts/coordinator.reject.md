Mode: the human REJECTED round {round} of {task_id}.
Human note: "{human_note}"
1. commit with subject "{task_id} round {round}: rejected — <reason>" and a body
   summarising the review score and the human note.
2. Decide which stage must be redone: RED if the tests are at fault or the
   note concerns tests; otherwise GREEN.
3. Call submit_instructions for round {next_round}, including the human note
   verbatim and the specific changes required.
