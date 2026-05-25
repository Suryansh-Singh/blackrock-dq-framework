from __future__ import annotations

import logging
import uuid
from typing import Any

import great_expectations as gx
import pandas as pd

from validators.base import BaseCheck, CheckResult

logger = logging.getLogger("dq_framework.checks")
_GE_CONTEXT: Any = None


def _get_context() -> Any:
    global _GE_CONTEXT
    if _GE_CONTEXT is None:
        _GE_CONTEXT = gx.get_context()
    return _GE_CONTEXT


def _make_batch(df: pd.DataFrame, asset_label: str) -> Any:
    """
    Register `df` as a fresh GE Batch using the GE 1.3.x fluent API.

    Uses a uuid suffix on the asset name so that repeated calls with the
    same label (e.g. from multiple notebook re-runs) never collide.

    Returns
    -------
    batch : GE Batch object — call batch.validate(expectation) on it.
    """
    context    = _get_context()
    unique_tag = uuid.uuid4().hex[:8]          # e.g. "3f2a1b0c"
    ds_name    = f"ds_{asset_label}_{unique_tag}"
    asset_name = f"asset_{asset_label}_{unique_tag}"
    batch_name = f"batch_{asset_label}_{unique_tag}"

    data_source = context.data_sources.add_pandas(name=ds_name)
    data_asset  = data_source.add_dataframe_asset(name=asset_name)
    batch_def   = data_asset.add_batch_definition_whole_dataframe(batch_name)
    batch       = batch_def.get_batch(batch_parameters={"dataframe": df})
    return batch


class NotNullCheck(BaseCheck):
    """
    Fails rows where `column` is NULL, empty string, or whitespace-only.

    GE Expectation
    --------------
    gx.expectations.ExpectColumnValuesToNotBeNull

    Extra layer (beyond GE)
    -----------------------
    GE treats the empty string "" as non-null.  We add a pandas mask that
    also catches empty / whitespace-only strings — extremely common in
    financial CSV exports from legacy systems (SAP, Murex, Calypso, etc.).
    """

    name = "NotNullCheck"

    def __init__(self, column: str) -> None:
        self.column = column

    def validate(self, df: pd.DataFrame) -> CheckResult:
        logger.debug("[NotNullCheck] column='%s'", self.column)

        batch     = _make_batch(df, f"notnull_{self.column}")
        ge_result = batch.validate(
            gx.expectations.ExpectColumnValuesToNotBeNull(column=self.column)
        )
        ge_success = bool(ge_result.success)

        null_mask  = df[self.column].isna()
        empty_mask = (
            df[self.column].astype(str).str.strip().eq("") & ~null_mask
        )
        failed_idx = df.index[null_mask | empty_mask]

        # combined pass/fail: GE result AND our extended empty-string check
        passed = ge_success and len(failed_idx) == 0

        return CheckResult(
            check_name=self.name,
            column=self.column,
            passed=passed,
            failed_indices=failed_idx,
            metadata={
                "ge_success":  ge_success,
                "null_count":  int(null_mask.sum()),
                "empty_count": int(empty_mask.sum()),
            },
        )


class UniqueCheck(BaseCheck):
    """
    Fails ALL rows that participate in a duplicated value in `column` excluding nulls
    (first occurrence + every subsequent occurrence).

    GE Expectation
    --------------
    gx.expectations.ExpectColumnValuesToBeUnique

    Design note
    -----------
    The code flags every row in a duplicate group (keep=False) rather than just
    the second occurrence.  In financial data (transaction IDs, holding IDs),
    the first occurrence of a duplicate is equally suspect and must be investigated.
    """

    name = "UniqueCheck"

    def __init__(self, column: str) -> None:
        self.column = column

    def validate(self, df: pd.DataFrame) -> CheckResult:
        logger.debug("[UniqueCheck] column='%s'", self.column)

        # Run GE on non-null rows only (GE unique check ignores NULLs)
        non_null_df = df[
            df[self.column].notna()
            & (df[self.column].astype(str).str.strip() != "")
        ]
        batch     = _make_batch(non_null_df, f"unique_{self.column}")
        ge_result = batch.validate(
            gx.expectations.ExpectColumnValuesToBeUnique(column=self.column)
        )
        ge_success = bool(ge_result.success)

        # pandas: flag ALL participating rows in any duplicate group
        dup_mask   = non_null_df.duplicated(subset=[self.column], keep=False)
        failed_idx = non_null_df.index[dup_mask]

        passed = ge_success and len(failed_idx) == 0

        return CheckResult(
            check_name=self.name,
            column=self.column,
            passed=passed,
            failed_indices=failed_idx,
            metadata={
                "ge_success":      ge_success,
                "duplicate_count": int(dup_mask.sum()),
            },
        )


# Maps config dtype string → (GE type_list,  Python coercion callable)
_DTYPE_REGISTRY: dict[str, tuple[list[str], Any]] = {
    "int":   (["int", "int64", "int32", "int16", "int8", "INTEGER"], int),
    "float": (["float", "float64", "float32", "FLOAT", "DOUBLE"],    float),
    "str":   (["str", "object", "STRING", "TEXT"],                   str),
    "date":  (["datetime64", "date", "DATETIME", "DATE"],            None),  # uses pd.to_datetime
}


class DTypeCheck(BaseCheck):
    """
    Validates that every non-null value in `column` is coercible to
    `expected_dtype`.

    Two-layer approach
    ------------------
    Layer 1 (GE): ExpectColumnValuesToBeInTypeList — checks the pandas
                  dtype of the column as a whole.
    Layer 2 (pandas): row-level coercion attempt — catches individual
                  "N/A", "TBD", "UNKNOWN" values stored as object dtype
                  that would pass the structural check but are semantically
                  wrong.  Extremely common in financial data.

    Supported dtype strings (in dq_config.yaml)
    --------------------------------------------
      int, float, str, date
    """

    name = "DTypeCheck"

    def __init__(self, column: str, expected_dtype: str) -> None:
        if expected_dtype not in _DTYPE_REGISTRY:
            raise ValueError(
                f"Unsupported dtype '{expected_dtype}' for column '{column}'. "
                f"Supported: {list(_DTYPE_REGISTRY)}"
            )
        self.column         = column
        self.expected_dtype = expected_dtype
        self._ge_types, self._coerce = _DTYPE_REGISTRY[expected_dtype]

    def _can_coerce(self, value: object) -> bool:
        """Return True if `value` can be converted to the expected type."""
        if pd.isna(value):
            return True                          # nulls are handled by NotNullCheck
        raw = str(value).strip()
        if raw == "":
            return True
        try:
            if self.expected_dtype == "date":
                pd.to_datetime(raw)
            else:
                self._coerce(raw)
            return True
        except (ValueError, TypeError):
            return False

    def validate(self, df: pd.DataFrame) -> CheckResult:
        logger.debug(
            "[DTypeCheck] column='%s' expected='%s'",
            self.column, self.expected_dtype,
        )

        batch     = _make_batch(df, f"dtype_{self.column}")
        ge_result = batch.validate(
            gx.expectations.ExpectColumnValuesToBeInTypeList(
                column=self.column,
                type_list=self._ge_types,
            )
        )
        ge_success = bool(ge_result.success)

        non_null_mask = (
            df[self.column].notna()
            & (df[self.column].astype(str).str.strip() != "")
        )
        coerce_fail = df.loc[non_null_mask, self.column].apply(
            lambda v: not self._can_coerce(v)
        )
        failed_idx = df[non_null_mask].index[coerce_fail]

        passed = len(failed_idx) == 0

        return CheckResult(
            check_name=self.name,
            column=self.column,
            passed=passed,
            failed_indices=failed_idx,
            metadata={
                "ge_success":        ge_success,
                "expected_dtype":    self.expected_dtype,
                "coercion_failures": int(coerce_fail.sum()),
            },
        )