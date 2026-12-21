Stage: RED. Write failing tests for every criterion in the packet.
Each new test must fail because the behaviour is not implemented yet
(assertion error or NotImplementedError), not because of syntax, import or
collection errors. Do not change existing tests unless the packet says so.
Do not write implementation code.
When a target module or symbol does not exist yet, guard the import inside
try/except ImportError (setting the symbol to None) and assert the symbol
is not None and behaves as specified, so pytest collects the test and fails
with an AssertionError in RED. Never define fake target classes or stubs in
the test file to make tests pass.
{previous_failure}
