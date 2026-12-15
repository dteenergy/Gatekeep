"""Retry limits and no-progress detection for Gatekeep task loops."""

from typing import Iterable

from gatekeep.engine import TaskState


class LoopStop(Exception):
    """Raised when a loop must stop and move to BLOCKED."""

    def __init__(
        self,
        message: str,
        stage: str,
        evidence: dict[str, object],
    ) -> None:
        """Initialize a loop stop with stage and verification evidence."""
        super().__init__(message)
        self.stage = stage
        self.evidence = evidence


class LoopController:
    """Track RED, GREEN, and review retry limits and progress."""

    def __init__(
        self,
        red_max: int,
        green_max: int,
        review_max: int,
    ) -> None:
        """Initialize per-stage retry limits and attempt history."""
        self.limits = {
            "RED": red_max,
            "GREEN": green_max,
            "REVIEW": review_max,
        }
        self.attempts = {stage: 0 for stage in self.limits}
        self.previous_attempt: dict[str, tuple[str, tuple[str, ...]]] = {}

    def record_attempt(
        self,
        stage: str,
        diff_hash: str,
        failing_tests: Iterable[str],
    ) -> bool:
        """Record an attempt and return whether the loop may continue."""
        if stage not in self.limits:
            raise ValueError(f"unknown loop stage: {stage}")

        normalized_failures = tuple(sorted(set(failing_tests)))
        self.attempts[stage] += 1

        if self.attempts[stage] > self.limits[stage]:
            raise LoopStop(
                f"{stage} retry limit reached",
                stage=stage,
                evidence={
                    "attempt": self.attempts[stage],
                    "limit": self.limits[stage],
                    "diff_hash": diff_hash,
                    "failing_tests": list(normalized_failures),
                },
            )

        current_attempt = (diff_hash, normalized_failures)
        previous_attempt = self.previous_attempt.get(stage)
        self.previous_attempt[stage] = current_attempt

        if previous_attempt == current_attempt:
            raise LoopStop(
                f"{stage} no progress",
                stage=stage,
                evidence={
                    "attempt": self.attempts[stage],
                    "diff_hash": diff_hash,
                    "failing_tests": list(normalized_failures),
                },
            )

        return True

    def blocked_transition(self, stop: LoopStop) -> TaskState:
        """Map a loop stop to the BLOCKED task state."""
        stop.evidence["stage"] = stop.stage
        return TaskState.BLOCKED
