"""Prompt token estimation and context overflow guard."""


class PromptGuardError(Exception):
    """Raised when an assembled prompt exceeds role capacity."""


def estimate_prompt_tokens(text: str) -> int:
    """Estimate prompt tokens for context-guard purposes."""
    if not text:
        return 0
    byte_length = len(text.encode("utf-8"))
    character_estimate = (len(text) + 3) // 4
    byte_estimate = (byte_length + 3) // 4
    return max(1, character_estimate, byte_estimate)


def validate_prompt_size(
    prompt: str,
    num_ctx: int,
    reserved_output_tokens: int,
) -> int:
    """Return estimated prompt tokens or raise CONTEXT_OVERFLOW."""
    if num_ctx < 1:
        raise PromptGuardError(
            "CONTEXT_OVERFLOW: num_ctx must be positive"
        )
    if reserved_output_tokens < 0:
        raise PromptGuardError(
            "CONTEXT_OVERFLOW: reserved_output_tokens cannot be negative"
        )

    estimated = estimate_prompt_tokens(prompt)
    available = num_ctx - reserved_output_tokens
    if estimated > available:
        raise PromptGuardError(
            f"CONTEXT_OVERFLOW: estimated prompt tokens {estimated} "
            f"exceed available context {available}"
        )
    return estimated
