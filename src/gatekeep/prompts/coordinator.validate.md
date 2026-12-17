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
