# DQ Framework — BlackRock Data Quality
Built with Great Expectations v1.3.14 and pandas.

---

## Quick Start

```bash
pip install -r requirements.txt
python main.py
```

RAW data is auto-generated on first run if the folder is empty.

---

## Project Structure

```
dq_framework/
|
|-- main.py                   - Entry point
|-- generate_data.py          - generates synthetic test data with injected errors
|-- requirements.txt
|
|-- config/
|   |-- dq_config.yaml        - All DQ rules (config-driven)
|
|-- validators/
|   |-- base.py               - BaseCheck ABC + CheckResult dataclass
|   |-- checks.py             - the three checks: NotNull, Unique, DType
|   |-- data_validator.py     - orchestrates the pipeline for one file
|
|-- utils/
|   |-- decorators.py         - @execution_logger
|
|-- RAW/                      - Input CSVs (auto-generated)
|-- ERR/                      - Failed-record output CSVs
|-- logs/                     - Rotating audit log files
```

---

## Design

### Base class + pluggable checks

All validation logic lives in subclasses of `BaseCheck`. Each subclass 
implements one check and nothing else. `DataValidator` only ever talks to
the base class interface, it doesn't know or care which checks are running.

Adding a new check means writing one new class in `checks.py`. 
Nothing else in the codebase needs to change.

### Config-driven rules

Validation rules are declared in `dq_config.yaml`, not hardcoded:

```yaml
transactions:
  not_null_columns: [transaction_id, amount]
  unique_columns:   [transaction_id]
  dtype_columns:
    amount: float
    transaction_date: date
```

To add coverage for a new file, add a YAML block. No Python changes needed.

### @execution_logger decorator

Applied to `DataValidator.run()`. Logs start time, end time, elapsed ms,
and SUCCESS/FAILURE status with full traceback on exceptions. 
Kept as a decorator so it can be dropped onto any method without touching its logic.

### Great Expectations integration

```python
context     = gx.get_context()
data_source = context.data_sources.add_pandas(name=ds_name)
data_asset  = data_source.add_dataframe_asset(name=asset_name)
batch       = batch_def.get_batch(batch_parameters={"dataframe": df})
```

Each check maps to one GE expectation:

| Check          | GE Expectation |
|----------------|----------------|
| `NotNullCheck` | `ExpectColumnValuesToNotBeNull` |
| `UniqueCheck`  | `ExpectColumnValuesToBeUnique` |
| `DTypeCheck`   | `ExpectColumnValuesToBeInTypeList` |

GE handles the structural check. Pandas handles row-level identification
of exactly which rows failed, GE alone doesn't give you the indices you
need to write the ERR file.

### Two-layer dtype check

GE checks the column dtype at a structural level. The pandas layer tries
to coerce each value individually. This catches things like `"N/A"` or
`"TBD"` sitting in a float column, GE sees `object` dtype and flags the
column, but you need the row-level pass to know which rows to write to ERR.

One thing worth noting: `pd.read_csv` with `dtype=str` still silently
converts `"N/A"`, `"NULL"`, `"none"` etc. to NaN by default. Added
`keep_default_na=False` to prevent this, without it the dtype check
misses those values entirely because they've already been converted to
null before the check runs.

### ERR file deduplication

Failed row indices from all checks are union-merged before writing to ERR.
A row that fails three checks appears once in the file, not three times.
Per-check failure counts still show up in the console summary.

---

## A few things beyond the spec

**Rotating log file** - full DEBUG trail per run, capped so it doesn't
fill disk. Each run gets a short UUID (`run_id`) stamped in the filename
and every log line, so you can correlate across runs.

**Non-zero exit code** - exits with `1` if any file has failures, `0` if
clean. Makes it usable in an Airflow task without any extra wrapper logic.

**Empty string treated as null** - GE's not-null check passes on `""`.
The pandas layer catches blank and whitespace-only cells separately.
Financial CSV exports from older systems often write `""` instead of
leaving the cell empty, so this matters in practice.

---

## Sample Run Output 1


```
========================================================================
  BLACKROCK DATA QUALITY FRAMEWORK - EXECUTION SUMMARY
========================================================================
  Run ID   : C9FD6F43
  Started  : 2026-05-23 09:55:18
  Elapsed  : 7.88s
------------------------------------------------------------------------
  File                           Scanned    Failed    Fail %  Status
------------------------------------------------------------------------
  company_financials.csv             200        47    23.50%   FAIL
      -- NotNullCheck   col=company_id           FAIL 10 rows
      -- NotNullCheck   col=company_name         PASS
      -- NotNullCheck   col=sector               FAIL 5 rows
      -- NotNullCheck   col=revenue              FAIL 11 rows
      -- NotNullCheck   col=net_income           PASS
      -- NotNullCheck   col=fiscal_year          PASS
      -- UniqueCheck    col=company_id           FAIL 16 rows
      -- DTypeCheck     col=company_id           PASS
      -- DTypeCheck     col=company_name         PASS
      -- DTypeCheck     col=sector               PASS
      -- DTypeCheck     col=currency             PASS
      -- DTypeCheck     col=revenue              PASS
      -- DTypeCheck     col=net_income           FAIL 6 rows
      -- DTypeCheck     col=total_assets         PASS
      -- DTypeCheck     col=total_debt           PASS
      -- DTypeCheck     col=roe                  PASS
      -- DTypeCheck     col=fiscal_year          PASS
    ERR -> C:\Users\ssury\Documents\my files\winning strategy\Projects\dq_framework\ERR\company_financials_failed.csv
  portfolio_holdings.csv             150        35    23.33%   FAIL
      -- NotNullCheck   col=holding_id           FAIL 4 rows
      -- NotNullCheck   col=portfolio_id         PASS
      -- NotNullCheck   col=isin                 FAIL 7 rows
      -- NotNullCheck   col=quantity             PASS
      -- NotNullCheck   col=market_value         FAIL 9 rows
      -- UniqueCheck    col=holding_id           FAIL 14 rows
      -- DTypeCheck     col=holding_id           PASS
      -- DTypeCheck     col=portfolio_id         PASS
      -- DTypeCheck     col=isin                 PASS
      -- DTypeCheck     col=asset_class          PASS
      -- DTypeCheck     col=quantity             FAIL 5 rows
      -- DTypeCheck     col=price                PASS
      -- DTypeCheck     col=market_value         PASS
      -- DTypeCheck     col=as_of_date           PASS
    ERR -> C:\Users\ssury\Documents\my files\winning strategy\Projects\dq_framework\ERR\portfolio_holdings_failed.csv
  transactions.csv                   300        59    19.67%   FAIL
      -- NotNullCheck   col=transaction_id       FAIL 12 rows
      -- NotNullCheck   col=account_id           FAIL 16 rows
      -- NotNullCheck   col=amount               FAIL 12 rows
      -- NotNullCheck   col=transaction_date     PASS
      -- UniqueCheck    col=transaction_id       FAIL 20 rows
      -- DTypeCheck     col=transaction_id       PASS
      -- DTypeCheck     col=account_id           PASS
      -- DTypeCheck     col=transaction_type     PASS
      -- DTypeCheck     col=amount               FAIL 7 rows
      -- DTypeCheck     col=currency             PASS
      -- DTypeCheck     col=transaction_date     PASS
      -- DTypeCheck     col=status               PASS
    ERR -> C:\Users\ssury\Documents\my files\winning strategy\Projects\dq_framework\ERR\transactions_failed.csv
------------------------------------------------------------------------
  TOTAL                              650       141    21.69%  FAILURES FOUND 
========================================================================
```

## Sample Run Output 2

-- In the second run I deleted all company ids and checked if code was able to find 100% error in null check, which it did.
Also in unique check, it passed for all records since all records were null and null does not satisfy to be unique.


```
========================================================================
  BLACKROCK DATA QUALITY FRAMEWORK - EXECUTION SUMMARY
========================================================================
  Run ID   : 66DCEEB5
  Started  : 2026-05-23 09:34:00
  Elapsed  : 7.84s
------------------------------------------------------------------------
  File                           Scanned    Failed    Fail %  Status
------------------------------------------------------------------------
  company_financials.csv             200       200   100.00%   FAIL
      -- NotNullCheck   col=company_id           FAIL 200 rows
      -- NotNullCheck   col=company_name         PASS
      -- NotNullCheck   col=sector               FAIL 5 rows
      -- NotNullCheck   col=revenue              FAIL 11 rows
      -- NotNullCheck   col=net_income           PASS
      -- NotNullCheck   col=fiscal_year          PASS
      -- UniqueCheck    col=company_id           PASS
      -- DTypeCheck     col=company_id           PASS
      -- DTypeCheck     col=company_name         PASS
      -- DTypeCheck     col=sector               PASS
      -- DTypeCheck     col=currency             PASS
      -- DTypeCheck     col=revenue              PASS
      -- DTypeCheck     col=net_income           FAIL 6 rows
      -- DTypeCheck     col=total_assets         PASS
      -- DTypeCheck     col=total_debt           PASS
      -- DTypeCheck     col=roe                  PASS
      -- DTypeCheck     col=fiscal_year          PASS
    ERR -> C:\Users\ssury\Documents\my files\winning strategy\Projects\dq_framework\ERR\company_financials_failed.csv
  portfolio_holdings.csv             150        36    24.00%   FAIL
      -- NotNullCheck   col=holding_id           FAIL 4 rows
      -- NotNullCheck   col=portfolio_id         PASS
      -- NotNullCheck   col=isin                 FAIL 7 rows
      -- NotNullCheck   col=quantity             PASS
      -- NotNullCheck   col=market_value         FAIL 9 rows
      -- UniqueCheck    col=holding_id           FAIL 14 rows
      -- DTypeCheck     col=holding_id           PASS
      -- DTypeCheck     col=portfolio_id         PASS
      -- DTypeCheck     col=isin                 PASS
      -- DTypeCheck     col=asset_class          PASS
      -- DTypeCheck     col=quantity             FAIL 5 rows
      -- DTypeCheck     col=price                PASS
      -- DTypeCheck     col=market_value         PASS
      -- DTypeCheck     col=as_of_date           PASS
    ERR -> C:\Users\ssury\Documents\my files\winning strategy\Projects\dq_framework\ERR\portfolio_holdings_failed.csv
  transactions.csv                   300        59    19.67%   FAIL
      -- NotNullCheck   col=transaction_id       FAIL 12 rows
      -- NotNullCheck   col=account_id           FAIL 16 rows
      -- NotNullCheck   col=amount               FAIL 12 rows
      -- NotNullCheck   col=transaction_date     PASS
      -- UniqueCheck    col=transaction_id       FAIL 20 rows
      -- DTypeCheck     col=transaction_id       PASS
      -- DTypeCheck     col=account_id           PASS
      -- DTypeCheck     col=transaction_type     PASS
      -- DTypeCheck     col=amount               FAIL 7 rows
      -- DTypeCheck     col=currency             PASS
      -- DTypeCheck     col=transaction_date     PASS
      -- DTypeCheck     col=status               PASS
    ERR -> C:\Users\ssury\Documents\my files\winning strategy\Projects\dq_framework\ERR\transactions_failed.csv
------------------------------------------------------------------------
  TOTAL                              650       295    45.38%  FAILURES FOUND 
========================================================================
```


## Sample Run Output 3

-- In the third run I have provided perfect files with no issues. 


```
========================================================================
  BLACKROCK DATA QUALITY FRAMEWORK - EXECUTION SUMMARY
========================================================================
  Run ID   : F172A856
  Started  : 2026-05-23 09:50:40
  Elapsed  : 6.94s
------------------------------------------------------------------------
  File                           Scanned    Failed    Fail %  Status
------------------------------------------------------------------------
  company_financials.csv              10         0     0.00%   PASS
      -- NotNullCheck   col=company_id           PASS
      -- NotNullCheck   col=company_name         PASS
      -- NotNullCheck   col=sector               PASS
      -- NotNullCheck   col=revenue              PASS
      -- NotNullCheck   col=net_income           PASS
      -- NotNullCheck   col=fiscal_year          PASS
      -- UniqueCheck    col=company_id           PASS
      -- DTypeCheck     col=company_id           PASS
      -- DTypeCheck     col=company_name         PASS
      -- DTypeCheck     col=sector               PASS
      -- DTypeCheck     col=currency             PASS
      -- DTypeCheck     col=revenue              PASS
      -- DTypeCheck     col=net_income           PASS
      -- DTypeCheck     col=total_assets         PASS
      -- DTypeCheck     col=total_debt           PASS
      -- DTypeCheck     col=roe                  PASS
      -- DTypeCheck     col=fiscal_year          PASS
  portfolio_holdings.csv              11         0     0.00%   PASS
      -- NotNullCheck   col=holding_id           PASS
      -- NotNullCheck   col=portfolio_id         PASS
      -- NotNullCheck   col=isin                 PASS
      -- NotNullCheck   col=quantity             PASS
      -- NotNullCheck   col=market_value         PASS
      -- UniqueCheck    col=holding_id           PASS
      -- DTypeCheck     col=holding_id           PASS
      -- DTypeCheck     col=portfolio_id         PASS
      -- DTypeCheck     col=isin                 PASS
      -- DTypeCheck     col=asset_class          PASS
      -- DTypeCheck     col=quantity             PASS
      -- DTypeCheck     col=price                PASS
      -- DTypeCheck     col=market_value         PASS
      -- DTypeCheck     col=as_of_date           PASS
  transactions.csv                     9         0     0.00%   PASS
      -- NotNullCheck   col=transaction_id       PASS
      -- NotNullCheck   col=account_id           PASS
      -- NotNullCheck   col=amount               PASS
      -- NotNullCheck   col=transaction_date     PASS
      -- UniqueCheck    col=transaction_id       PASS
      -- DTypeCheck     col=transaction_id       PASS
      -- DTypeCheck     col=account_id           PASS
      -- DTypeCheck     col=transaction_type     PASS
      -- DTypeCheck     col=amount               PASS
      -- DTypeCheck     col=currency             PASS
      -- DTypeCheck     col=transaction_date     PASS
      -- DTypeCheck     col=status               PASS
------------------------------------------------------------------------
  TOTAL                               30         0     0.00%  ALL PASS 
========================================================================
```

