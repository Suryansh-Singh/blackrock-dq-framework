"""
main.py
-------
Entry point for the BlackRock Data Quality Framework.

Execution flow
--------------
1.  Bootstrap logging (console + rotating file handler)
2.  Load YAML config (config/dq_config.yaml)
3.  Discover CSV files under /RAW
4.  For each file that has a config entry, run DataValidator
5.  Aggregate results across all files
6.  Print formatted execution summary to console
7.  Exit with code 1 if any file has failures, else 0

Design extras (beyond the brief)
---------------------------------
-> Rotating file log   – keeps audit trail without bloating disk
-> Graceful skipping   – files without a config entry are warned, not crashed
-> Non-zero exit code  – CI/CD pipeline can act on failures
-> run_id stamping     – every run gets a UUID so logs are correlate-able
-> Summary table       – right-aligned columns with pass/fail
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import uuid
from datetime import datetime
from typing import Any

import yaml                                          # PyYAML – stdlib-adjacent

from generate_data import generate_all
from validators.data_validator import DataValidator, FileValidationResult

# ── paths ──────────────────────────────────────────────────────────────────────
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
RAW_DIR    = os.path.join(BASE_DIR, "RAW")
ERR_DIR    = os.path.join(BASE_DIR, "ERR")
LOG_DIR    = os.path.join(BASE_DIR, "logs")
CONFIG_PATH = os.path.join(BASE_DIR, "config", "dq_config.yaml")

# ── ANSI colour codes (graceful degradation on Windows / non-TTY) ─────────────
_SUPPORTS_COLOUR = hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

def _c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _SUPPORTS_COLOUR else text

GREEN  = "32"
RED    = "31"
YELLOW = "33"
CYAN   = "36"
BOLD   = "1"
DIM    = "2"


def _setup_logging(run_id: str) -> logging.Logger:
    os.makedirs(LOG_DIR, exist_ok=True)

    root = logging.getLogger("dq_framework")
    root.setLevel(logging.DEBUG)

    # Clear existing handlers (Jupyter keeps kernel alive between runs,
    # so without this each re-run stacks another handler causing duplicate lines)
    for h in root.handlers[:]:
        h.close()
        root.removeHandler(h)

    fmt = logging.Formatter(
        fmt="%(asctime)s  %(levelname)-8s  [%(name)s]  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # console handler - INFO and above
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    # rotating file handler - DEBUG and above (full audit trail)
    log_file = os.path.join(LOG_DIR, f"dq_run_{run_id}.log")
    fh = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8",
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    root.addHandler(ch)
    root.addHandler(fh)

    return root


def _load_config(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    if not isinstance(config, dict):
        raise ValueError(f"Invalid config format in {path}")
    return config


def _discover_raw_files(raw_dir: str) -> list[str]:
    """Return absolute paths of all .csv files under raw_dir."""
    paths = []
    for entry in sorted(os.scandir(raw_dir), key=lambda e: e.name):
        if entry.is_file() and entry.name.lower().endswith(".csv"):
            paths.append(entry.path)
    return paths


def _print_summary(
    results:   list[FileValidationResult],
    run_id:    str,
    started_at: datetime,
) -> None:
    elapsed = (datetime.now() - started_at).total_seconds()

    print()
    print(_c("=" * 72, BOLD))
    print(_c("  BLACKROCK DATA QUALITY FRAMEWORK - EXECUTION SUMMARY", BOLD))
    print(_c("=" * 72, BOLD))
    print(f"  Run ID   : {run_id}")
    print(f"  Started  : {started_at.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Elapsed  : {elapsed:.2f}s")
    print(_c("-" * 72, DIM))

    # per-file rows
    col_w = [28, 10, 10, 10, 8]
    header = (
        f"  {'File':<{col_w[0]}}"
        f"{'Scanned':>{col_w[1]}}"
        f"{'Failed':>{col_w[2]}}"
        f"{'Fail %':>{col_w[3]}}"
        f"{'Status':>{col_w[4]}}"
    )
    print(_c(header, BOLD))
    print(_c("-" * 72, DIM))

    total_scanned = 0
    total_failed  = 0

    for r in results:
        total_scanned += r.total_records
        total_failed  += r.failed_records
        status_str = _c(" PASS", GREEN) if r.passed else _c(" FAIL", RED)
        fail_pct   = f"{r.failure_pct:.2f}%"
        colour     = GREEN if r.passed else RED
        print(
            f"  {r.filename:<{col_w[0]}}"
            f"{r.total_records:>{col_w[1]},}"
            f"{r.failed_records:>{col_w[2]},}"
            f"{_c(fail_pct, colour):>{col_w[3] + (9 if _SUPPORTS_COLOUR else 0)}}"
            f"  {status_str}"
        )

        # per-check detail
        for cr in r.check_results:
            chk_status = _c("PASS", GREEN) if cr.passed else _c(f"FAIL {cr.failure_count:,} rows", RED)
            print(f"    {'':2}-- {cr.check_name:<14} col={cr.column:<20} {chk_status}")

        if r.err_file:
            print(_c(f"    ERR -> {r.err_file}", YELLOW))

    print(_c("-" * 72, DIM))
    overall_pct = (total_failed / total_scanned * 100) if total_scanned else 0
    overall_ok  = total_failed == 0
    tot_status  = _c("ALL PASS ", GREEN) if overall_ok else _c("FAILURES FOUND ", RED)

    print(
        f"  {'TOTAL':<{col_w[0]}}"
        f"{total_scanned:>{col_w[1]},}"
        f"{total_failed:>{col_w[2]},}"
        f"{_c(f'{overall_pct:.2f}%', GREEN if overall_ok else RED):>{col_w[3] + (9 if _SUPPORTS_COLOUR else 0)}}"
        f"  {tot_status}"
    )
    print(_c("=" * 72, BOLD))
    print()


def main() -> int:
    run_id     = str(uuid.uuid4())[:8].upper()
    started_at = datetime.now()
    log        = _setup_logging(run_id)

    log.info("=" * 60)
    log.info("DQ Framework starting  |  run_id=%s", run_id)
    log.info("=" * 60)

    # 1. Generate sample data (idempotent – skips if files exist)
    if not os.path.isdir(RAW_DIR) or not any(f.endswith(".csv") for f in os.listdir(RAW_DIR)):
        log.info("RAW folder empty - generating synthetic data")
        generate_all()
    else:
        log.info("RAW data already present - skipping generation.")

    # 2. Load config
    log.info("Loading DQ config: %s", CONFIG_PATH)
    try:
        config = _load_config(CONFIG_PATH)
    except Exception as exc:
        log.critical("Failed to load config: %s", exc)
        return 2

    # 3. Discover files
    raw_files = _discover_raw_files(RAW_DIR)
    log.info("Discovered %d CSV file(s) in RAW/", len(raw_files))

    if not raw_files:
        log.warning("No CSV files found in %s - nothing to validate.", RAW_DIR)
        return 0

    # 4. Validate each file
    results: list[FileValidationResult] = []
    for raw_path in raw_files:
        stem = os.path.splitext(os.path.basename(raw_path))[0]  # e.g. "company_financials"
        if stem not in config:
            log.warning("No config entry for '%s' - skipping.", stem)
            continue

        validator = DataValidator(
            raw_path=raw_path,
            err_dir=ERR_DIR,
            file_config=config[stem],
        )
        result = validator.run()
        results.append(result)

    # 5. Print summary
    _print_summary(results, run_id, started_at)

    # 6. Exit code for CI/CD
    return 1 if any(not r.passed for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
