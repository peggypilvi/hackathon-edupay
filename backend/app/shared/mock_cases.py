"""Offline response doubles for tests. This module is not registered with FastAPI."""

import json
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[3]


class MockCase(NamedTuple):
    method: str
    path: str
    status: int
    body: dict


def _read(relative_path: str) -> dict:
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


def load_mock_case(owner: str, name: str) -> MockCase:
    """Return a fresh, synthetic API response selected explicitly by case name."""
    method, path, status, body = _read("contracts/mock_cases.json")[owner][name]
    if "example" in body:
        body = _read("contracts/examples.json")[body["example"]]
    elif "fixture_key" in body:
        fixture = _read("fixtures/demo.json")
        body = {"data": fixture[body["fixture_key"]], "revision": fixture["revision"]}
    return MockCase(method, "/api/v1" + path, status, body)
