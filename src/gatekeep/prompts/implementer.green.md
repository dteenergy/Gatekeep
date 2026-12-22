Stage: GREEN. Write the minimum code that makes all tests pass, within the
packet's write_paths. Frozen tests (do not modify): {frozen_tests}.
Keep existing tests passing. Do not remove or skip tests.
Workflow:
1. Read the frozen tests first so your implementation matches their exact
   imports, symbols, and assertions.
2. Implement the code under the packet's write_paths.
3. Call `run_tests` and verify that all tests pass (returncode 0) before
   calling `submit_done(stage="GREEN")`. If a frozen test fails because it
   imports a path outside your `write_paths` or contradicts SPEC.md, call
   `object_to_test` instead of submitting failing tests.
{previous_failure}
