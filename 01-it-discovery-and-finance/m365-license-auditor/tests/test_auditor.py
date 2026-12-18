import csv
import json
from pathlib import Path

import pytest

from auditor import AuditInputError, analyze, load_pricing
from graph_client import E3_SKU_ID, MockDataError, MockGraphClient, generate_mock_data
from reporting import write_reports


ROOT = Path(__file__).resolve().parents[1]


def _generated_data(tmp_path):
    generate_mock_data(tmp_path, seed=42)
    client = MockGraphClient(tmp_path)
    currency, prices = load_pricing(ROOT / "pricing.json")
    return client, currency, prices


def test_mock_data_is_reproducible_and_matches_scenario(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    generate_mock_data(first, seed=123)
    generate_mock_data(second, seed=123)

    assert (first / "users.json").read_bytes() == (second / "users.json").read_bytes()
    assert (first / "subscribed_skus.json").read_bytes() == (
        second / "subscribed_skus.json"
    ).read_bytes()
    users = MockGraphClient(first).get_users()
    assert len(users) == 280
    assert sum(not user["accountEnabled"] for user in users) == 18
    assert sum(user["department"] == "Corporate" for user in users) == 140
    assert sum(user["department"] == "Warehouse" for user in users) == 80
    assert sum(user["department"] == "Retail" for user in users) == 30
    assert sum(user["employeeType"] == "Service Account" for user in users) == 12
    assert all(user["assignedLicenses"][0]["skuId"] == E3_SKU_ID for user in users)


def test_analyze_reports_distinct_potential_savings_and_review_candidates(tmp_path):
    client, currency, prices = _generated_data(tmp_path)
    result = analyze(client.get_users(), client.get_subscribed_skus(), currency, prices)
    totals = result["totals"]
    financial = {row["metric"]: row for row in result["financial_summary"]}

    assert totals["purchased_seats"] == 300
    assert totals["assigned_seats"] == 280
    assert totals["unassigned_seats"] == 20
    assert totals["disabled_review_candidates"] == 18
    assert totals["annual_potential_savings"] == "15960.00"
    assert totals["licence_allocation_rate"] == "93.33"
    assert totals["current_annual_expenditure"] == "126000.00"
    assert totals["projected_annual_expenditure"] == "110040.00"
    assert totals["potential_cost_reduction"] == "12.67"
    assert financial["Purchased licences"]["value"] == "300"
    assert financial["Assigned licences"]["value"] == "280"
    assert financial["Unassigned licences"]["value"] == "20"
    assert financial["Licence allocation rate"]["value"] == "93.33"
    assert financial["Current annual expenditure"]["value"] == "126000.00"
    assert financial["Potential annual savings"]["value"] == "15960.00"
    assert financial["Projected annual expenditure"]["value"] == "110040.00"
    assert financial["Potential cost reduction"]["value"] == "12.67"
    disabled_findings = [
        finding for finding in result["findings"]
        if finding["review_status"] == "REVIEW_CANDIDATE"
    ]
    assert len(disabled_findings) == 18
    assert all(
        "no automatic licence removal" in finding["recommended_action"].lower()
        for finding in disabled_findings
    )
    assert all(finding["simulated_data"] == "YES" for finding in result["findings"])


def test_analysis_rejects_subscription_assignment_mismatch(tmp_path):
    client, currency, prices = _generated_data(tmp_path)
    subscriptions = client.get_subscribed_skus()
    subscriptions[0]["consumedUnits"] = 279

    with pytest.raises(AuditInputError, match="user assignments"):
        analyze(client.get_users(), subscriptions, currency, prices)


def test_pricing_rejects_negative_or_invalid_prices(tmp_path):
    pricing_path = tmp_path / "pricing.json"
    pricing_path.write_text(
        json.dumps({"currency": "CAD", "monthly_price_per_user": {"SPE_E3": -1}}),
        encoding="utf-8",
    )

    with pytest.raises(AuditInputError, match="non-negative"):
        load_pricing(pricing_path)


def test_mock_client_reports_malformed_graph_payload(tmp_path):
    (tmp_path / "users.json").write_text('{"users": []}', encoding="utf-8")

    with pytest.raises(MockDataError, match="value"):
        MockGraphClient(tmp_path).get_users()


def test_mock_client_rejects_unmarked_graph_payload(tmp_path):
    (tmp_path / "users.json").write_text('{"value": []}', encoding="utf-8")

    with pytest.raises(MockDataError, match="simulation marker"):
        MockGraphClient(tmp_path).get_users()


def test_reports_export_findings_and_financial_summary(tmp_path):
    client, currency, prices = _generated_data(tmp_path)
    result = analyze(client.get_users(), client.get_subscribed_skus(), currency, prices)
    findings_path, summary_path = write_reports(result, tmp_path / "reports")

    with findings_path.open(encoding="utf-8", newline="") as file:
        findings = list(csv.DictReader(file))
    with summary_path.open(encoding="utf-8", newline="") as file:
        summary = {row["metric"]: row for row in csv.DictReader(file)}
    assert len(findings) == 280
    assert summary["Potential annual savings"]["value"] == "15960.00"
    assert summary["Potential annual savings"]["currency"] == "CAD"
    assert summary["Potential annual savings"]["unit"] == "annual"
    assert summary["Potential annual savings"]["classification"] == "Simulated potential"