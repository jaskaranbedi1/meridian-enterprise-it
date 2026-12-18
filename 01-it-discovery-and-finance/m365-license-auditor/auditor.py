"""Read-only analysis of Microsoft Graph-shaped user and subscription data."""

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Tuple


class AuditInputError(ValueError):
    """Raised when audit input data is incomplete or inconsistent."""


def load_pricing(path: Path) -> Tuple[str, Dict[str, Decimal]]:
    """Load currency and monthly per-user prices keyed by SKU part number."""
    try:
        with path.open(encoding="utf-8") as pricing_file:
            data = json.load(pricing_file)
    except OSError as exc:
        raise AuditInputError("Unable to read pricing file '{}': {}".format(path, exc)) from exc
    except json.JSONDecodeError as exc:
        raise AuditInputError("Pricing file '{}' is not valid JSON: {}".format(path, exc)) from exc

    if not isinstance(data, dict):
        raise AuditInputError("Pricing file must contain a JSON object.")
    currency = data.get("currency")
    prices = data.get("monthly_price_per_user")
    if not isinstance(currency, str) or not currency.strip():
        raise AuditInputError("Pricing currency must be a non-empty string.")
    if not isinstance(prices, dict) or not prices:
        raise AuditInputError("monthly_price_per_user must be a non-empty object.")

    parsed_prices = {}
    for part_number, raw_price in prices.items():
        if not isinstance(part_number, str) or not part_number.strip():
            raise AuditInputError("Pricing SKU part numbers must be non-empty strings.")
        if isinstance(raw_price, bool):
            raise AuditInputError("Price for '{}' must be a non-negative number.".format(part_number))
        try:
            price = Decimal(str(raw_price))
        except (InvalidOperation, ValueError):
            raise AuditInputError("Price for '{}' must be a non-negative number.".format(part_number))
        if not price.is_finite() or price < 0:
            raise AuditInputError("Price for '{}' must be a non-negative number.".format(part_number))
        parsed_prices[part_number] = price
    return currency.strip().upper(), parsed_prices


def analyze(
    users: Iterable[Mapping[str, Any]],
    subscriptions: Iterable[Mapping[str, Any]],
    currency: str,
    monthly_prices: Mapping[str, Decimal],
) -> Dict[str, Any]:
    """Validate source data and return account findings and a financial summary."""
    users = list(users)
    subscriptions = list(subscriptions)
    if not isinstance(currency, str) or not currency.strip():
        raise AuditInputError("Currency must be a non-empty string.")
    if not users:
        raise AuditInputError("User data must contain at least one user.")
    if not subscriptions:
        raise AuditInputError("Subscription data must contain at least one SKU.")

    normalized_prices = {}
    if not isinstance(monthly_prices, Mapping) or not monthly_prices:
        raise AuditInputError("Monthly prices must be a non-empty mapping.")
    for part_number, raw_price in monthly_prices.items():
        if not isinstance(part_number, str) or not part_number.strip():
            raise AuditInputError("Pricing SKU part numbers must be non-empty strings.")
        if isinstance(raw_price, bool):
            raise AuditInputError("Price for '{}' must be a non-negative number.".format(part_number))
        try:
            price = Decimal(str(raw_price))
        except (InvalidOperation, ValueError):
            raise AuditInputError("Price for '{}' must be a non-negative number.".format(part_number))
        if not price.is_finite() or price < 0:
            raise AuditInputError("Price for '{}' must be a non-negative number.".format(part_number))
        normalized_prices[part_number] = price

    sku_details = {}
    for subscription in subscriptions:
        if not isinstance(subscription, Mapping):
            raise AuditInputError("Each subscription entry must be an object.")
        sku_id = _required_string(subscription, "skuId", "subscription")
        part_number = _required_string(subscription, "skuPartNumber", "subscription")
        if sku_id in sku_details:
            raise AuditInputError("Duplicate subscription SKU ID '{}'.".format(sku_id))
        enabled_capacity = _non_negative_integer(
            _nested(subscription, "prepaidUnits", "enabled", "subscription"), "enabled capacity"
        )
        consumed_units = _non_negative_integer(
            subscription.get("consumedUnits"), "consumedUnits"
        )
        if consumed_units > enabled_capacity:
            raise AuditInputError(
                "SKU '{}' has more consumed units than enabled capacity.".format(part_number)
            )
        if part_number not in normalized_prices:
            raise AuditInputError("No monthly price configured for SKU '{}'.".format(part_number))
        product_name = subscription.get("productName") or _product_name(part_number)
        if not isinstance(product_name, str) or not product_name.strip():
            raise AuditInputError("Product name for SKU '{}' must be a non-empty string.".format(part_number))
        sku_details[sku_id] = {
            "sku_part_number": part_number,
            "product_name": product_name.strip(),
            "capacity": enabled_capacity,
            "consumed": consumed_units,
        }

    seen_user_ids = set()
    actual_assignments = {sku_id: 0 for sku_id in sku_details}
    disabled_assignments = {sku_id: 0 for sku_id in sku_details}
    findings = []
    for user in users:
        if not isinstance(user, Mapping):
            raise AuditInputError("Each user entry must be an object.")
        user_id = _required_string(user, "id", "user")
        if user_id in seen_user_ids:
            raise AuditInputError("Duplicate user ID '{}'.".format(user_id))
        seen_user_ids.add(user_id)
        display_name = _required_string(user, "displayName", "user")
        principal_name = _required_string(user, "userPrincipalName", "user")
        enabled = user.get("accountEnabled")
        if not isinstance(enabled, bool):
            raise AuditInputError("User '{}' accountEnabled must be a boolean.".format(user_id))
        assigned_licenses = user.get("assignedLicenses")
        if not isinstance(assigned_licenses, list):
            raise AuditInputError("User '{}' assignedLicenses must be a list.".format(user_id))

        user_skus = []
        seen_user_skus = set()
        for assignment in assigned_licenses:
            if not isinstance(assignment, dict):
                raise AuditInputError("User '{}' has an invalid licence assignment.".format(user_id))
            sku_id = _required_string(assignment, "skuId", "licence assignment")
            if sku_id not in sku_details:
                raise AuditInputError(
                    "User '{}' has an assignment for unknown SKU '{}'.".format(user_id, sku_id)
                )
            if sku_id in seen_user_skus:
                raise AuditInputError(
                    "User '{}' has duplicate assignments for SKU '{}'.".format(user_id, sku_id)
                )
            seen_user_skus.add(sku_id)
            actual_assignments[sku_id] += 1
            if not enabled:
                disabled_assignments[sku_id] += 1
            user_skus.append(sku_id)

        product_names = [
            sku_details[sku_id]["product_name"] for sku_id in user_skus
        ]
        is_review_candidate = not enabled and bool(user_skus)
        if is_review_candidate:
            finding = "Disabled account with assigned licence"
            action = "Review status and business need; no automatic licence removal."
        elif user_skus:
            finding = "Assigned licence"
            action = "No action indicated by this finding."
        else:
            finding = "No assigned licence"
            action = "No action indicated by this finding."
        findings.append(
            {
                "simulated_data": "YES",
                "user_id": user_id,
                "display_name": display_name,
                "user_principal_name": principal_name,
                "department": str(user.get("department", "")),
                "employee_type": str(user.get("employeeType", "")),
                "account_enabled": enabled,
                "assigned_products": "; ".join(product_names),
                "assigned_sku_ids": "; ".join(user_skus),
                "finding": finding,
                "review_status": "REVIEW_CANDIDATE" if is_review_candidate else "NONE",
                "recommended_action": action,
            }
        )

    sku_summary = []
    total_purchased = 0
    total_assigned = 0
    total_unused = 0
    total_disabled_candidates = 0
    total_monthly_unused_savings = Decimal("0.00")
    total_monthly_disabled_savings = Decimal("0.00")
    for sku_id, detail in sku_details.items():
        purchased = detail["capacity"]
        consumed = detail["consumed"]
        if actual_assignments[sku_id] != consumed:
            raise AuditInputError(
                "SKU '{}' reports {} consumed units but {} user assignments were found.".format(
                    detail["sku_part_number"], consumed, actual_assignments[sku_id]
                )
            )
        unused = purchased - consumed
        disabled = disabled_assignments[sku_id]
        price = normalized_prices[detail["sku_part_number"]]
        unused_savings = price * unused
        disabled_savings = price * disabled
        sku_summary.append(
            {
                "sku_id": sku_id,
                "sku_part_number": detail["sku_part_number"],
                "product_name": detail["product_name"],
                "purchased_seats": purchased,
                "assigned_seats": consumed,
                "unused_seats": unused,
                "disabled_review_candidate_seats": disabled,
                "potential_seats_for_reduction": unused + disabled,
                "monthly_price_per_user": _money(price),
                "potential_annual_savings": _money((unused_savings + disabled_savings) * 12),
            }
        )
        total_purchased += purchased
        total_assigned += consumed
        total_unused += unused
        total_disabled_candidates += disabled
        total_monthly_unused_savings += unused_savings
        total_monthly_disabled_savings += disabled_savings

    total_annual_unused = total_monthly_unused_savings * 12
    total_annual_disabled = total_monthly_disabled_savings * 12
    current_annual_expenditure = sum(
        normalized_prices[detail["sku_part_number"]] * detail["capacity"] * 12
        for detail in sku_details.values()
    )
    potential_annual_savings = total_annual_unused + total_annual_disabled
    projected_annual_expenditure = current_annual_expenditure - potential_annual_savings
    allocation_rate = (
        Decimal(total_assigned) / Decimal(total_purchased) * 100
        if total_purchased
        else Decimal("0")
    )
    potential_cost_reduction = (
        potential_annual_savings / current_annual_expenditure * 100
        if current_annual_expenditure
        else Decimal("0")
    )
    financial_rows = [
        _financial_row(
            "Purchased licences",
            total_purchased,
            "licences",
            "",
            "Inventory",
        ),
        _financial_row(
            "Assigned licences",
            total_assigned,
            "licences",
            "",
            "Inventory",
        ),
        _financial_row(
            "Unassigned licences",
            total_unused,
            "licences",
            "",
            "Inventory",
        ),
        _financial_row(
            "Licence allocation rate",
            _percentage(allocation_rate),
            "percent",
            "",
            "Calculated",
            "Assigned licences divided by purchased licences.",
        ),
        _financial_row(
            "Current annual expenditure",
            _money(current_annual_expenditure),
            "annual",
            currency,
            "Simulated current run rate",
            "Calculated from purchased licences and configured monthly prices.",
        ),
        _financial_row(
            "Potential annual savings",
            _money(potential_annual_savings),
            "annual",
            currency,
            "Simulated potential",
            "Includes unassigned capacity and disabled-account licences requiring review; not guaranteed.",
        ),
        _financial_row(
            "Projected annual expenditure",
            _money(projected_annual_expenditure),
            "annual",
            currency,
            "Simulated projection",
            "Current annual expenditure less potential savings; assumes approved reductions.",
        ),
        _financial_row(
            "Potential cost reduction",
            _percentage(potential_cost_reduction),
            "percent",
            "",
            "Simulated potential",
            "Potential annual savings divided by current annual expenditure.",
        ),
    ]
    return {
        "findings": findings,
        "sku_summary": sku_summary,
        "financial_summary": financial_rows,
        "totals": {
            "users": len(users),
            "purchased_seats": total_purchased,
            "assigned_seats": total_assigned,
            "unassigned_seats": total_unused,
            "disabled_review_candidates": total_disabled_candidates,
            "licence_allocation_rate": _percentage(allocation_rate),
            "current_annual_expenditure": _money(current_annual_expenditure),
            "annual_potential_savings": _money(potential_annual_savings),
            "projected_annual_expenditure": _money(projected_annual_expenditure),
            "potential_cost_reduction": _percentage(potential_cost_reduction),
            "currency": currency.strip().upper(),
        },
    }


def _required_string(record: Mapping[str, Any], key: str, label: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AuditInputError("{} field '{}' must be a non-empty string.".format(label, key))
    return value.strip()


def _non_negative_integer(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AuditInputError("{} must be a non-negative integer.".format(label))
    return value


def _nested(record: Mapping[str, Any], parent: str, key: str, label: str) -> Any:
    value = record.get(parent)
    if not isinstance(value, dict) or key not in value:
        raise AuditInputError("{} must include '{}.{}'.".format(label, parent, key))
    return value[key]


def _product_name(part_number: str) -> str:
    known_products = {"SPE_E3": "Microsoft 365 E3"}
    return known_products.get(part_number, part_number)


def _money(amount: Decimal) -> str:
    return "{:.2f}".format(amount.quantize(Decimal("0.01")))


def _percentage(amount: Decimal) -> str:
    return "{:.2f}".format(amount.quantize(Decimal("0.01")))


def _financial_row(
    metric: str,
    value: Any,
    unit: str,
    currency: str,
    classification: str,
    notes: str = "",
) -> Dict[str, str]:
    return {
        "simulated_data": "YES",
        "metric": metric,
        "value": str(value),
        "currency": currency,
        "unit": unit,
        "classification": classification,
        "notes": notes,
    }
