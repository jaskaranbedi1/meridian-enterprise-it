# Meridian Retail Group - Microsoft 365 Licence Auditor

A small, read-only Python audit tool that evaluates **synthetic Microsoft Graph-shaped data** for Meridian Retail Group. It never connects to Microsoft 365, uses no tenant credentials, and cannot change accounts or licences.

## What it does

- Generates repeatable mock users and subscription data in the familiar Graph `value` collection format.
- Reads user assignments and subscribed SKU capacity from local JSON files.
- Resolves assigned SKU IDs to product names using the subscription catalogue.
- Flags disabled accounts with assigned licences as **review candidates only**.
- Reports purchased, assigned, and unassigned licences, allocation rate, annual expenditure, potential savings, projected expenditure, and potential cost reduction.
- Exports account findings and a financial summary to CSV.

The generated scenario has 140 corporate employees, 80 warehouse employees, 30 retail employees, 18 disabled former employees, and 12 service accounts. All 280 mock accounts have one Microsoft 365 E3 assignment. The tenant-shaped subscription data reports 300 purchased seats and 280 consumed seats.

## Requirements

- Python 3.9 or later
- `pytest` to run the automated tests

The application runtime uses only the Python standard library.

## Setup and execution

From the project directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py --generate-mock --seed 42
```

By default, the application loads `data/users.json` and `data/subscribed_skus.json`, reads configurable prices from `pricing.json`, and writes:

- `reports/audit_findings.csv`
- `reports/financial_summary.csv`

Regenerate the deterministic fixture with another seed using `python main.py --generate-mock --seed 7`. To use another directory or pricing file, pass `--data-dir`, `--reports-dir`, or `--pricing`. These flags only affect local files; there is no Graph API mode.

## Pricing and savings interpretation

`pricing.json` sets a currency and a monthly per-user price keyed by SKU part number. The included E3 price is CAD $35 per user per month.

For the included scenario, the financial summary tracks:

| Metric | Simulated result |
| --- | ---: |
| Purchased licences | 300 |
| Assigned licences | 280 |
| Unassigned licences | 20 |
| Licence allocation rate | 93.33% |
| Current annual expenditure | CAD $126,000 |
| Potential annual savings | CAD $15,960 |
| Projected annual expenditure | CAD $110,040 |
| Potential cost reduction | 12.67% |

Current annual expenditure is calculated from purchased licences at configured monthly prices (300 x CAD $35 x 12). Potential savings combine unassigned purchased capacity (CAD $8,400/year) and disabled-account licence review candidates (CAD $7,560/year). These are simulated, at-renewal estimates, not guaranteed savings. The 20 unused seats are distinct from the 18 seats currently assigned to disabled accounts. Disabled-account licences must be reviewed and approved by an administrator; this tool does not recommend automatic removal. Projected expenditure and cost reduction assume all potential reductions are approved. Service-account assignments remain included in the active assignment count.

## Tests

```bash
pytest -q
```

The test suite checks deterministic generation, expected scenario totals, input validation, review-only treatment of disabled accounts, savings arithmetic, and CSV export.

## Architecture

- `graph_client.py` generates and loads local Graph-shaped mock JSON. Its client is local-only and performs no network calls.
- `auditor.py` validates input, maps subscription SKU IDs to product names, identifies findings, and calculates potential costs.
- `reporting.py` exports CSV output.
- `main.py` provides the command-line flow and error handling.
- `data/` contains the mock source payloads; `pricing.json` contains editable prices; `tests/` contains pytest coverage.

The module boundary in `graph_client.py` is intended to make a future Graph-backed retrieval implementation possible. Any such integration is out of scope here and must add explicit authentication, permissions, and read-only safeguards; this project currently has no network or credential functionality.