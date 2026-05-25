"""
validators/data_validator.py
-----------------------------
DataValidator orchestrates the full DQ pipeline for one CSV file:

    1. Read CSV from /RAW  (all columns as str to preserve raw values)
    2. Build check suite from config (config-driven, no hardcoding)
    3. Execute each check via BaseCheck.run()
    4. Union all failed row indices across checks
    5. Write failed rows to /ERR/<stem>_failed.csv
    6. Return FileValidationResult for summary reporting

Design notes
------------
-> Config-driven: rules come entirely from dq_config.yaml.
  Adding rules for a new file = new YAML block, no Python changes.
-> @execution_logger: applied to run() so every file's pipeline is
  uniformly logged with start/end/elapsed/status.
-> ERR file deduplication: failed indices are union-merged so each row
  appears exactly once regardless of how many checks it failed.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from utils.decorators import execution_logger
from validators.base import BaseCheck, CheckResult
from validators.checks import DTypeCheck, NotNullCheck, UniqueCheck

logger = logging.getLogger("dq_framework.validator")

@dataclass
class FileValidationResult:
    """
    Aggregated result for one input file.

    Attributes
    ----------
    filename        : base name of the processed CSV
    total_records   : rows loaded from RAW
    failed_records  : distinct rows that failed at least one check
    check_results   : list of individual CheckResult objects
    err_file        : absolute path written to ERR/ (empty if no failures)
    """
    filename:       str
    total_records:  int
    failed_records: int
    check_results:  list[CheckResult] = field(default_factory=list)
    err_file:       str = ""

    @property
    def failure_pct(self) -> float:
        if self.total_records == 0:
            return 0.0
        return round((self.failed_records / self.total_records) * 100, 2)

    @property
    def passed(self) -> bool:
        return self.failed_records == 0


def _not_null_checks(columns: list[str]) -> list[BaseCheck]:
    return [NotNullCheck(col) for col in columns]


def _unique_checks(columns: list[str]) -> list[BaseCheck]:
    return [UniqueCheck(col) for col in columns]


def _dtype_checks(col_dtype_map: dict[str, str]) -> list[BaseCheck]:
    return [DTypeCheck(col, dtype) for col, dtype in col_dtype_map.items()]


class DataValidator:
    """
    Orchestrates the end-to-end DQ pipeline for one CSV file.

    Parameters
    ----------
    raw_path    : absolute path to the source CSV in /RAW
    err_dir     : directory where failed-record CSVs are written
    file_config : dict parsed from the YAML block for this file, e.g.::

        {
          "not_null_columns": ["id", "name"],
          "unique_columns":   ["id"],
          "dtype_columns":    {"id": "str", "amount": "float"},
        }
    """

    def __init__(
        self,
        raw_path:    str,
        err_dir:     str,
        file_config: dict[str, Any],
    ) -> None:
        self.raw_path    = raw_path
        self.err_dir     = err_dir
        self.file_config = file_config
        self.filename    = os.path.basename(raw_path)
        os.makedirs(err_dir, exist_ok=True)


    def _build_checks(self) -> list[BaseCheck]:
        """Instantiate every check declared in this file's config section."""
        checks: list[BaseCheck] = []

        if cols := self.file_config.get("not_null_columns"):
            checks.extend(_not_null_checks(cols))

        if cols := self.file_config.get("unique_columns"):
            checks.extend(_unique_checks(cols))

        if col_map := self.file_config.get("dtype_columns"):
            checks.extend(_dtype_checks(col_map))

        return checks

    def _write_err_file(
        self,
        df:         pd.DataFrame,
        failed_idx: pd.Index,
    ) -> str:
        """
        Write all failed rows (union across checks) to /ERR/<stem>_failed.csv.
        Returns the written path, or empty string if there were no failures.
        """
        if failed_idx.empty:
            return ""

        stem     = os.path.splitext(self.filename)[0]
        err_path = os.path.join(self.err_dir, f"{stem}_failed.csv")
        df.loc[failed_idx].to_csv(err_path, index=False)
        logger.info("[%s] ERR file written -> %s", self.filename, err_path)
        return err_path

    @execution_logger
    def run(self) -> FileValidationResult:
        """
        Full validation pipeline decorated with @execution_logger.

        Steps
        -----
        1. Load CSV (all columns as str to preserve raw values)
        2. Build check suite from config
        3. Execute each check; union failed indices
        4. Write ERR file
        5. Return FileValidationResult
        """
        logger.info("[%s] Reading: %s", self.filename, self.raw_path)
        # keep_default_na=False prevents pandas from silently converting "N/A", "NULL",
        # "none" etc. to NaN before checks run. found this out when net_income dtype
        # failures weren't showing up despite clear bad values in the raw file.
        df = pd.read_csv(self.raw_path, dtype=str, keep_default_na=False)
        total = len(df)
        logger.info("[%s] Records loaded: %d", self.filename, total)

        checks = self._build_checks()
        logger.info("[%s] Checks to execute: %d", self.filename, len(checks))

        check_results: list[CheckResult] = []
        all_failed_idx = pd.Index([], dtype="int64")

        for check in checks:
            col = getattr(check, "column", "N/A")
            logger.info(
                "[%s] Running %-14s -> col='%s'",
                self.filename, check.name, col,
            )
            result = check.run(df)
            check_results.append(result)

            if result.passed:
                logger.info(
                    "[%s] [PASS] %-14s col='%s'",
                    self.filename, result.check_name, result.column,
                )
            else:
                all_failed_idx = all_failed_idx.union(result.failed_indices)
                logger.warning(
                    "[%s] [FAIL] %-14s col='%s'  failures=%d",
                    self.filename, result.check_name,
                    result.column, result.failure_count,
                )

        err_path = self._write_err_file(df, all_failed_idx)

        return FileValidationResult(
            filename=self.filename,
            total_records=total,
            failed_records=len(all_failed_idx),
            check_results=check_results,
            err_file=err_path,
        )