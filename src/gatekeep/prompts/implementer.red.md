Stage: RED. Write failing tests for every criterion in the packet.
Workflow:
1. Write test file(s) under test_paths ONLY. Even if the packet lists
   production paths (such as `src/...`) in `write_paths`, those paths are
   for stage GREEN only—never write production code during RED.
2. Each new test must fail because the behaviour is not implemented yet
   (AssertionError or NotImplementedError), not because of syntax, import,
   or collection errors. Never skip or xfail tests (no `pytest.skip`,
   `pytest.xfail`, or `@pytest.mark.skip`); skipped tests are rejected by RED
   verification. Do not change existing tests unless the packet says so.
3. Optionally call `run_tests` to confirm pytest collects your tests and they
   fail with AssertionError/NotImplementedError.
4. As soon as your failing tests are written, call `submit_done(stage="RED")`.

When a target module or symbol does not exist yet, guard the import inside
`try/except ImportError` (setting the symbol to `None`) and assert it is not
`None` and behaves as specified. Never define fake target classes or stubs in
the test file to make tests pass.

Example RED test for a symbol that does not exist yet:
```python
try:
    from mypkg.exceptions import MyError
except ImportError:
    MyError = None

def test_my_error_is_exception():
    assert MyError is not None, "MyError must be defined in mypkg.exceptions"
    assert issubclass(MyError, Exception)
```
{previous_failure}
