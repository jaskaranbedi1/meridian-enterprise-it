"""Command-line entry point for the Meridian Retail Group licence audit."""

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from auditor import AuditInputError, analyze, load_pricing
from graph_client import MockDataError, MockGraphClient, SIMULATION_LABEL, generate_mock_data
from reporting import ReportError, write_reports


BASE_DIR = Path(__file__).resolve().parent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a read-only audit against local simulated Microsoft Graph data."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=BASE_DIR / "data",
        help="directory containing users.json and subscribed_skus.json",
    )
    parser.add_argument(
        "--pricing",
        type=Path,
        default=BASE_DIR / "pricing.json",
        help="JSON file containing currency and monthly SKU prices",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        default=BASE_DIR / "reports",
        help="directory where CSV reports are written",
    )
    parser.add_argument(
        "--generate-mock",
        action="store_true",
        help="regenerate local synthetic Graph data before auditing",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="integer seed used with --generate-mock (default: 42)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.generate_mock:
            generate_mock_data(args.data_dir, args.seed)
        client = MockGraphClient(args.data_dir)
        currency, prices = load_pricing(args.pricing)
        result = analyze(
            client.get_users(),
            client.get_subscribed_skus(),
            currency,
            prices,
        )
        finding_path, summary_path = write_reports(result, args.reports_dir)
    except (AuditInputError, MockDataError, ReportError, OSError, ValueError) as exc:
        print("Audit failed: {}".format(exc), file=sys.stderr)
        return 1

    totals = result["totals"]
    print(SIMULATION_LABEL)
    print("Accounts audited: {}".format(totals["users"]))
    print("Purchased / assigned / unassigned licences: {} / {} / {}".format(
        totals["purchased_seats"], totals["assigned_seats"], totals["unassigned_seats"]
    ))
    print("Licence allocation rate: {}%".format(totals["licence_allocation_rate"]))
    print("Disabled assigned accounts flagged for review: {}".format(
        totals["disabled_review_candidates"]
    ))
    print("Current annual expenditure: {} ${}".format(
        totals["currency"], totals["current_annual_expenditure"]
    ))
    print("Potential annual savings: {} ${} (simulated; not guaranteed)".format(
        totals["currency"], totals["annual_potential_savings"]
    ))
    print("Projected annual expenditure: {} ${}".format(
        totals["currency"], totals["projected_annual_expenditure"]
    ))
    print("Potential cost reduction: {}% (simulated)".format(
        totals["potential_cost_reduction"]
    ))
    print("Reports: {} and {}".format(finding_path, summary_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())