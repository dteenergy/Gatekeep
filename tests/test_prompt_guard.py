import pytest

from gatekeep.prompt_guard import (
    PromptGuardError,
    estimate_prompt_tokens,
    validate_prompt_size,
)


@pytest.mark.criterion("AC-17")
def test_prompt_estimate_is_positive_and_deterministic() -> None:
    estimate_one = estimate_prompt_tokens("hello world")
    estimate_two = estimate_prompt_tokens("hello world")

    assert estimate_one > 0
    assert estimate_one == estimate_two


@pytest.mark.criterion("AC-17")
def test_prompt_below_reserved_context_limit_is_allowed() -> None:
    estimate = validate_prompt_size(
        prompt="small prompt",
        num_ctx=100,
        reserved_output_tokens=20,
    )

    assert estimate > 0


@pytest.mark.criterion("AC-17")
def test_exact_available_limit_is_allowed() -> None:
    estimate = estimate_prompt_tokens("x" * 40)

    result = validate_prompt_size(
        prompt="x" * 40,
        num_ctx=estimate + 20,
        reserved_output_tokens=20,
    )

    assert result == estimate


@pytest.mark.criterion("AC-17")
def test_overflow_raises_context_overflow_error() -> None:
    with pytest.raises(PromptGuardError, match="CONTEXT_OVERFLOW"):
        validate_prompt_size(
            prompt="x" * 1000,
            num_ctx=100,
            reserved_output_tokens=20,
        )
