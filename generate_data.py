"""
generate_data.py
----------------
Generates synthetic financial datasets for DQ framework testing.
Intentionally injects NULL, duplicate, and wrong-type records
so the validation checks have something to catch.
"""

import csv
import random
import os
from datetime import date, timedelta

RAW_DIR = os.path.join(os.path.dirname(__file__), "RAW")

    
def _random_date(start_year: int = 2020, end_year: int = 2024) -> str:
    start = date(start_year, 1, 1)
    end   = date(end_year, 12, 31)
    delta = (end - start).days
    return str(start + timedelta(days=random.randint(0, delta)))


SECTORS = ["Banking", "Insurance", "Asset Management", "Fintech", "Brokerage"]
CURRENCIES = ["USD", "EUR", "GBP", "INR", "JPY"]
COMPANIES = [
    "Apex Capital", "BlueStar Finance", "Crest Investments", "Delta Wealth",
    "Eagle Asset Mgmt", "Frontier Securities", "Global Fidelity",
    "Horizon Brokerage", "Indus Finance", "Jupiter Capital",
]
TRANSACTION_TYPES = ["BUY", "SELL", "TRANSFER", "DIVIDEND", "FEE", "REDEMPTION"]


# --- company_financials.csv ---

def _generate_company_financials(n: int = 200) -> str:
    filepath = os.path.join(RAW_DIR, "company_financials.csv")
    rows = []
    used_ids: set[str] = set()

    for i in range(1, n + 1):
        company_id = f"COMP{i:04d}"
        # Inject ~5 % duplicate IDs
        if i > 10 and random.random() < 0.05:
            company_id = random.choice(list(used_ids))
        used_ids.add(company_id)

        revenue  = round(random.uniform(1e6, 5e9), 2)
        net_income = round(revenue * random.uniform(-0.05, 0.30), 2)
        assets   = round(revenue * random.uniform(1.5, 10), 2)
        debt     = round(assets * random.uniform(0.1, 0.6), 2)
        roe      = round(random.uniform(-0.05, 0.40), 4)
        sector   = random.choice(SECTORS)
        currency = random.choice(CURRENCIES)
        fiscal_year = random.randint(2018, 2023)

        # Inject ~8 % NULL values across various columns
        if random.random() < 0.08:
            revenue = ""
        if random.random() < 0.06:
            sector = ""
        if random.random() < 0.04:
            company_id = ""

        # Inject ~4 % wrong datatype in numeric column
        if random.random() < 0.04:
            net_income = "N/A"

        rows.append([
            company_id, random.choice(COMPANIES), sector, currency,
            revenue, net_income, assets, debt, roe, fiscal_year,
        ])

    with open(filepath, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "company_id", "company_name", "sector", "currency",
            "revenue", "net_income", "total_assets", "total_debt",
            "roe", "fiscal_year",
        ])
        writer.writerows(rows)

    return filepath


# --- transactions.csv ---

def _generate_transactions(n: int = 300) -> str:
    filepath = os.path.join(RAW_DIR, "transactions.csv")
    rows = []
    used_txn_ids: set[str] = set()

    for i in range(1, n + 1):
        txn_id = f"TXN{random.randint(10000, 99999)}"
        if i > 20 and random.random() < 0.05:
            txn_id = random.choice(list(used_txn_ids)) if used_txn_ids else txn_id
        used_txn_ids.add(txn_id)

        amount   = round(random.uniform(100, 1_000_000), 2)
        currency = random.choice(CURRENCIES)
        txn_type = random.choice(TRANSACTION_TYPES)
        txn_date = _random_date()
        status   = random.choice(["SETTLED", "PENDING", "FAILED", "CANCELLED"])
        account_id = f"ACC{random.randint(1000, 9999)}"

        if random.random() < 0.07:
            amount = ""
        if random.random() < 0.05:
            account_id = ""
        if random.random() < 0.04:
            amount = "INVALID"
        if random.random() < 0.03:
            txn_id = ""

        rows.append([txn_id, account_id, txn_type, amount, currency, txn_date, status])

    with open(filepath, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "transaction_id", "account_id", "transaction_type",
            "amount", "currency", "transaction_date", "status",
        ])
        writer.writerows(rows)

    return filepath


# --- portfolio_holdings.csv ---

def _generate_portfolio_holdings(n: int = 150) -> str:
    filepath = os.path.join(RAW_DIR, "portfolio_holdings.csv")
    rows = []
    used_holding_ids: set[str] = set()

    for i in range(1, n + 1):
        holding_id  = f"HLD{i:05d}"
        if i > 15 and random.random() < 0.05:
            holding_id = random.choice(list(used_holding_ids))
        used_holding_ids.add(holding_id)

        portfolio_id = f"PF{random.randint(100, 999)}"
        isin         = f"US{random.randint(1000000000, 9999999999)}"
        quantity     = random.randint(1, 50000)
        price        = round(random.uniform(0.5, 5000), 4)
        market_value = round(quantity * price, 2)
        asset_class  = random.choice(["EQUITY", "BOND", "DERIVATIVE", "CASH", "COMMODITY"])
        as_of_date   = _random_date(2023, 2024)

        if random.random() < 0.06:
            isin = ""
        if random.random() < 0.05:
            market_value = ""
        if random.random() < 0.04:
            quantity = "TBD"
        if random.random() < 0.03:
            holding_id = ""

        rows.append([
            holding_id, portfolio_id, isin, asset_class,
            quantity, price, market_value, as_of_date,
        ])

    with open(filepath, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "holding_id", "portfolio_id", "isin", "asset_class",
            "quantity", "price", "market_value", "as_of_date",
        ])
        writer.writerows(rows)

    return filepath


def generate_all() -> list[str]:
    """Generate all sample datasets and return their file paths."""
    random.seed(42)           # reproducible runs
    os.makedirs(RAW_DIR, exist_ok=True)
    paths = [
        _generate_company_financials(),
        _generate_transactions(),
        _generate_portfolio_holdings(),
    ]
    print(f"[DataGenerator] Created {len(paths)} input files in {RAW_DIR}/")
    for p in paths:
        print(f"  - {os.path.basename(p)}")
    return paths


if __name__ == "__main__":
    generate_all()
