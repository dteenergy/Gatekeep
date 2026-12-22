"""Prompt token estimation and context overflow guard."""


_UTF8_CHUNK_SIZE = 65536


class PromptGuardError(Exception):
    """Raised when an assembled prompt exceeds role capacity."""


def _utf8_byte_length(text: str) -> int:
    """Compute UTF-8 byte length without copying the full string."""
    if text.isascii():
        return len(text)
    total = 0
    for start in range(0, len(text), _UTF8_CHUNK_SIZE):
        total += len(text[start : start + _UTF8_CHUNK_SIZE].encode("utf-8"))
    return total


def estimate_prompt_tokens(text: str) -> int:
    """Estimate prompt tokens for context-guard purposes."""
    if not text:
        return 0
    byte_length = _utf8_byte_length(text)
    character_estimate = (len(text) + 3) // 4
    byte_estimate = (byte_length + 3) // 4
    return max(1, character_estimate, byte_estimate)


def validate_prompt_length(
    char_length: int,
    byte_length: int,
    num_ctx: int,
    reserved_output_tokens: int,
) -> int:
    """Return estimated prompt tokens from precomputed lengths or raise CONTEXT_OVERFLOW."""
    if num_ctx < 1:
        raise PromptGuardError(
            "CONTEXT_OVERFLOW: num_ctx must be positive"
        )
    if reserved_output_tokens < 0:
        raise PromptGuardError(
            "CONTEXT_OVERFLOW: reserved_output_tokens cannot be negative"
        )

    if char_length == 0 and byte_length == 0:
        estimated = 0
    else:
        estimated = max(1, (char_length + 3) // 4, (byte_length + 3) // 4)
    available = num_ctx - reserved_output_tokens
    if estimated > available:
        raise PromptGuardError(
            f"CONTEXT_OVERFLOW: estimated prompt tokens {estimated} "
            f"exceed available context {available}"
        )
    return estimated


def validate_prompt_size(
    prompt: str,
    num_ctx: int,
    reserved_output_tokens: int,
) -> int:
    """Return estimated prompt tokens or raise CONTEXT_OVERFLOW."""
    return validate_prompt_length(
        len(prompt),
        _utf8_byte_length(prompt) if prompt else 0,
        num_ctx,
        reserved_output_tokens,
    )
