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
