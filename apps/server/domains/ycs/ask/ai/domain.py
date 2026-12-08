"""YCS Ask's transient model-error policy."""

from __future__ import annotations
from . import params

import asyncio


def is_transient_model_error(error: Exception) -> bool:
    """Retry timeouts and connection failures, but not provider throttling."""
    if isinstance(error, asyncio.TimeoutError):
        return True
    message = str(error).casefold()
    if any(marker in message for marker in params.RETRY.non_transient_error_substrings):
        return False
    return any(marker in message for marker in params.RETRY.transient_error_substrings)
