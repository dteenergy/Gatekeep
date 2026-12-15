"""Test-objection handling for frozen RED tests."""

from dataclasses import dataclass

from gatekeep.engine import TaskState


class TestObjectionError(Exception):
    """Raised when a test objection is invalid."""

    __test__ = False


class TestObjectionHandler:
    """Decide test objections against SPEC and freeze scope."""

    __test__ = False

    def __init__(
        self,
        frozen_tests: dict[str, str],
        criterion_tests: dict[str, tuple[str, ...]],
    ) -> None:
        """Initialize the frozen test map and test-to-criterion map."""
        self.frozen_tests = dict(frozen_tests)
        self.criterion_tests = dict(criterion_tests)

    def decide(
        self,
        test_id: str,
        criterion_id: str,
        spec_support: bool,
    ) -> "TestObjectionOutcome":
        """Apply a Coordinator decision to the frozen test and task state."""
        if test_id not in self.frozen_tests:
            raise TestObjectionError(f"test does not exist: {test_id}")
        if criterion_id not in self.criterion_tests:
            raise TestObjectionError(
                f"criterion does not exist: {criterion_id}"
            )
        if test_id not in self.criterion_tests[criterion_id]:
            raise TestObjectionError(
                f"test {test_id} is not tagged with criterion {criterion_id}"
            )

        if spec_support:
            released_tests = (test_id,)
            remaining_frozen_tests = dict(self.frozen_tests)
            remaining_frozen_tests.pop(test_id)
            return TestObjectionOutcome(
                state=TaskState.RED,
                released_tests=released_tests,
                remaining_frozen_tests=remaining_frozen_tests,
            )

        return TestObjectionOutcome(
            state=TaskState.BLOCKED,
            released_tests=(),
            remaining_frozen_tests=dict(self.frozen_tests),
        )


@dataclass(frozen=True)
class TestObjectionOutcome:
    """Result of applying a test objection."""

    state: TaskState
    released_tests: tuple[str, ...]
    remaining_frozen_tests: dict[str, str]
