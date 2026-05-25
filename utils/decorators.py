"""
utils/decorators.py
--------------------
Reusable decorator toolkit for the DQ framework.

Provides
--------
@execution_logger
    Wraps any callable with:
      -> START banner  - function name
      -> END banner    - elapsed time in milliseconds
      -> STATUS        - SUCCESS or FAILURE (with full traceback on failure)

Works transparently on plain functions, bound methods, and static methods.
Jupyter-safe: does not touch logging handlers.
"""

from __future__ import annotations

import functools
import logging
import time
import traceback
from typing import Any, Callable, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

logger = logging.getLogger("dq_framework.decorators")


def execution_logger(func: F) -> F:
    """
    Decorator that logs START / END / elapsed-time / STATUS for any callable.

    Usage
    -----
        @execution_logger
        def run(self): ...
    """

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        name      = func.__qualname__          # e.g. "DataValidator.run"
        sep       = "=" * 70
        dash      = "-" * 70

        logger.info(sep)
        logger.info("START  | %s", name)
        logger.info(sep)

        t0     = time.perf_counter()
        status = "SUCCESS"
        result = None

        try:
            result = func(*args, **kwargs)
        except Exception:
            status = "FAILURE"
            logger.error(" EXCEPTION in %s:\n%s", name, traceback.format_exc())
            raise
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1_000
            logger.info(dash)
            logger.info(
                "END    | %-45s | %-7s | %.1f ms",
                name, status, elapsed_ms,
            )
            logger.info(sep)

        return result

    return wrapper  # type: ignore[return-value]