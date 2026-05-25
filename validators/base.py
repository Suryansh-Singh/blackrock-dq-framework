from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import pandas as pd

logger = logging.getLogger("dq_framework.validators")


@dataclass
class CheckResult:
    """
    Immutable result produced by BaseCheck.run().

    Attributes
    ----------
    check_name      : human-readable name of the check class
    column          : column (or columns) that was inspected
    passed          : True when zero violations were found
    failed_indices  : pd.Index of row positions that failed
    metadata        : supplementary info (counts, dtype info, GE success flag)
    """
    check_name:     str
    column:         str
    passed:         bool
    # Explicit default factory avoids the None-passed-to-Index bug in pandas 2.x
    failed_indices: pd.Index = field(
        default_factory=lambda: pd.Index([], dtype="int64")
    )
    metadata:       dict = field(default_factory=dict)

    @property
    def failure_count(self) -> int:
        return len(self.failed_indices)

    def __repr__(self) -> str:
        status = "PASS" if self.passed else f"FAIL ({self.failure_count} rows)"
        return f"<CheckResult check={self.check_name!r} col={self.column!r} {status}>"


class BaseCheck(ABC):
    """
    Abstract base for all DQ checks.

    Contract
    --------
    Subclasses implement `validate(df)`.
    `run(df)` is the public entry-point; it wraps validate() with
    error-handling so a single failing check never crashes the pipeline.
    """

    name: str = "BaseCheck"

    def run(self, df: pd.DataFrame) -> CheckResult:
        """Public entry-point called by DataValidator."""
        try:
            return self.validate(df)
        except Exception as exc:
            logger.error(
                "[%s] Unexpected error on column='%s': %s",
                self.name, getattr(self, "column", "UNKNOWN"), exc,
            )
            # Always pass an explicit empty Index — never None or a missing field.
            # pd.Index(None) raises TypeError in pandas 2.x.
            return CheckResult(
                check_name=self.name,
                column=getattr(self, "column", "UNKNOWN"),
                passed=False,
                failed_indices=pd.Index([], dtype="int64"),
                metadata={"error": str(exc)},
            )

    @abstractmethod
    def validate(self, df: pd.DataFrame) -> CheckResult:
        """
        Core validation logic - implemented by every concrete check.

        Parameters
        ----------
        df : pd.DataFrame - the full dataset being validated

        Returns
        -------
        CheckResult
        """
        ...