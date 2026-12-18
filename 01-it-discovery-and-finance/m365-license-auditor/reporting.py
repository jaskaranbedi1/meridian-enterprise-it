"""CSV report generation for the licence audit."""

import csv
from pathlib import Path
from typing import Any, Dict, List, Tuple


class ReportError(OSError):
    """Raised when an audit report cannot be written."""


FINDING_COLUMNS = [
    "simulated_data",
    "user_id",
    "display_name",
    "user_principal_name",
    "department",
    "employee_type",
    "account_enabled",
    "assigned_products",
    "assigned_sku_ids",
    "finding",
    "review_status",
    "recommended_action",
]
FINANCIAL_COLUMNS = [
    "simulated_data",
    "metric",
    "value",
    "currency",
    "unit",
    "classification",
    "notes",
]


def write_reports(result: Dict[str, Any], output_dir: Path) -> Tuple[Path, Path]:
    """Write account findings and financial summary as CSV files."""
    output_dir = Path(output_dir)
    findings_path = output_dir / "audit_findings.csv"
    summary_path = output_dir / "financial_summary.csv"
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        _write_csv(findings_path, FINDING_COLUMNS, result["findings"])
        _write_csv(summary_path, FINANCIAL_COLUMNS, result["financial_summary"])
    except (OSError, KeyError, TypeError, csv.Error) as exc:
        raise ReportError("Unable to write CSV audit reports in '{}': {}".format(output_dir, exc)) from exc
    return findings_path, summary_path


def _write_csv(path: Path, columns: List[str], rows: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
