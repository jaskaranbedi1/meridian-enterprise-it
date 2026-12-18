"""Local-only Microsoft Graph-shaped mock data generation and retrieval."""

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List


E3_SKU_ID = "05e9a617-0261-4cee-bb44-138d3ef5d965"
SIMULATION_LABEL = "SIMULATED DATA - NOT CONNECTED TO A MICROSOFT TENANT"
_NAMESPACE = uuid.UUID("ae57f8ee-2daf-41b0-92e2-170bc10b18c9")


class MockDataError(ValueError):
    """Raised when local Graph-shaped mock data cannot be read."""


def generate_mock_data(data_dir: Path, seed: int = 42) -> None:
    """Write reproducible synthetic user and subscribed SKU payloads."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("Seed must be an integer.")
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    users = []
    _add_users(users, "corporate", "Corporate", 140, True, seed)
    _add_users(users, "warehouse", "Warehouse", 80, True, seed)
    _add_users(users, "retail", "Retail", 30, True, seed)
    _add_users(users, "former", "Former Employee", 18, False, seed)
    _add_users(users, "service", "Service Account", 12, True, seed)
    for user in users:
        user["assignedLicenses"] = [{"skuId": E3_SKU_ID, "disabledPlans": []}]

    user_payload = {
        "simulation": SIMULATION_LABEL,
        "generatedWithSeed": seed,
        "value": users,
    }
    sku_payload = {
        "simulation": SIMULATION_LABEL,
        "generatedWithSeed": seed,
        "value": [
            {
                "skuId": E3_SKU_ID,
                "skuPartNumber": "SPE_E3",
                "productName": "Microsoft 365 E3",
                "capabilityStatus": "Enabled",
                "consumedUnits": 280,
                "prepaidUnits": {"enabled": 300, "suspended": 0, "warning": 0},
            }
        ],
    }
    _write_json(data_dir / "users.json", user_payload)
    _write_json(data_dir / "subscribed_skus.json", sku_payload)


def _add_users(
    users: List[Dict[str, Any]],
    prefix: str,
    label: str,
    count: int,
    enabled: bool,
    seed: int,
) -> None:
    for index in range(1, count + 1):
        sequence = len(users) + 1
        identifier = str(uuid.uuid5(_NAMESPACE, "{}:{}:{}".format(seed, prefix, index)))
        users.append(
            {
                "id": identifier,
                "displayName": "{} {:03d}".format(label, index),
                "userPrincipalName": "{}{:03d}@meridian.example".format(prefix, index),
                "accountEnabled": enabled,
                "department": label if prefix != "former" else "Former Employee",
                "employeeType": "Service Account" if prefix == "service" else (
                    "Former Employee" if prefix == "former" else "Employee"
                ),
                "employeeId": "MRG{:04d}".format(sequence),
            }
        )


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    try:
        with path.open("w", encoding="utf-8") as output_file:
            json.dump(payload, output_file, indent=2, sort_keys=True)
            output_file.write("\n")
    except OSError as exc:
        raise MockDataError("Unable to write mock data '{}': {}".format(path, exc)) from exc


class MockGraphClient:
    """Read local mock Graph payloads; performs no network requests."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    def get_users(self) -> List[Dict[str, Any]]:
        return self._get_collection("users.json", "users")

    def get_subscribed_skus(self) -> List[Dict[str, Any]]:
        return self._get_collection("subscribed_skus.json", "subscriptions")

    def _get_collection(self, filename: str, collection_name: str) -> List[Dict[str, Any]]:
        path = self.data_dir / filename
        try:
            with path.open(encoding="utf-8") as input_file:
                payload = json.load(input_file)
        except OSError as exc:
            raise MockDataError("Unable to read mock data '{}': {}".format(path, exc)) from exc
        except json.JSONDecodeError as exc:
            raise MockDataError("Mock data '{}' is not valid JSON: {}".format(path, exc)) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
            raise MockDataError(
                "Mock data '{}' must contain a Graph-style 'value' array.".format(path)
            )
        if payload.get("simulation") != SIMULATION_LABEL:
            raise MockDataError(
                "Mock data '{}' is missing the required simulation marker.".format(path)
            )
        if any(not isinstance(item, dict) for item in payload["value"]):
            raise MockDataError(
                "Mock data '{}' contains an invalid {} entry.".format(path, collection_name)
            )
        return payload["value"]