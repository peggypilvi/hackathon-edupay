"""B 的學生交換文件 01–06（fixtures/documents/sample_set）整體驗收。

不呼叫任何抽取模型：用 expected/ 的預期 JSON 當手動草稿，走真實的匯入與確認 API，
驗證 22430 總額、5 筆款項與日期、補助 16330 → 14330、保險與訂金不重複計算。
"""

import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app

DOCS = Path(__file__).resolve().parents[2] / "fixtures" / "documents"
STEMS = [
    "01_admission_letter",
    "02_housing_contract",
    "03_tuition_statement",
    "04_insurance_notice",
    "05_scholarship_notice_zh",
    "06_host_grant_award",
]


def _expected(stem: str) -> dict:
    return json.loads((DOCS / "expected" / f"sample_{stem}.json").read_text(encoding="utf-8"))


@pytest.fixture
def client():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def database():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[database_session] = database
    try:
        with TestClient(app) as test_client:
            assert test_client.get("/api/v1/session").status_code == 200
            yield test_client
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def _confirm(client, draft_form: dict) -> dict:
    imported = client.post("/api/v1/documents/import", data={"manual": json.dumps(draft_form)})
    assert imported.status_code == 200, imported.text
    draft = imported.json()["data"]
    body = {
        "expected_revision": imported.json()["revision"],
        **{k: draft[k] for k in ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")},
    }
    for item in body["deductions"]:
        item["effective_status"] = "confirmed"
    confirmed = client.post(f"/api/v1/documents/{draft['extraction_id']}/confirm", json=body)
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()["data"]


def _first_five_documents() -> dict:
    merged = {"proposed_obligations": [], "deductions": [], "incomes": [], "excluded": [], "evidence": []}
    for stem in STEMS[:5]:
        for key, items in _expected(stem).items():
            merged[key].extend(items)
    return merged


def _net_total(obligations: list[dict]) -> Decimal:
    return sum((Decimal(o["net_amount"]) for o in obligations), Decimal("0"))


def test_documents_01_to_06_total_22430_in_five_payments(client):
    _confirm(client, _first_five_documents())
    obligations = client.get("/api/v1/obligations").json()["data"]

    # 01–05：5 筆款項。保險不另立款項，估計表與已扣的訂金不建立款項。
    assert len(obligations) == 5
    assert sorted(o["due_date"] for o in obligations) == [
        "2027-01-15", "2027-02-26", "2027-07-30", "2027-08-13", "2027-10-15",
    ]
    assert _net_total(obligations) == Decimal("24430")
    tuition = next(o for o in obligations if o["name"] == "Fall 2027 tuition balance")
    assert Decimal(tuition["net_amount"]) == Decimal("16330")  # 已含訂金抵扣，不能再扣一次
    assert not any("insurance" in o["name"].lower() or o["name"] == "SHIP" for o in obligations)

    # 06：補助 2000 連到學費，學費 16330 → 14330，總額 22430
    award = _expected("06_host_grant_award")["excluded"][0]["candidate_data"]
    data = _confirm(client, {"deductions": [{
        "id": str(uuid4()), "obligation_id": tuition["id"], "amount": award["amount"],
        "currency": award["currency"], "effective_status": "confirmed",
    }]})
    assert data["event_id"] is not None
    listed = client.get("/api/v1/obligations").json()["data"]
    assert len(listed) == 5
    assert Decimal(next(o for o in listed if o["id"] == tuition["id"])["net_amount"]) == Decimal("14330")
    assert _net_total(listed) == Decimal("22430")

    # 住宿費不套用補助
    housing = [o for o in listed if o["payee"] == "CRU Residential Life"]
    assert _net_total(housing) == Decimal("7600")


def test_scholarship_is_twd_income_not_a_deduction(client):
    _confirm(client, _first_five_documents())
    incomes = client.get("/api/v1/incomes").json()["data"]
    assert sorted((i["currency"], Decimal(i["amount"])) for i in incomes) == [
        ("TWD", Decimal("60000")), ("TWD", Decimal("90000")),
    ]
    obligations = client.get("/api/v1/obligations").json()["data"]
    assert all(Decimal(o["net_amount"]) == Decimal(o["gross_amount"]) for o in obligations)  # 收入沒有被當成抵扣


def test_answer_key_agrees_with_expected_files():
    key = json.loads((DOCS / "sample_set" / "answer_key.json").read_text(encoding="utf-8"))["documents"]
    payable = [
        item
        for stem in STEMS
        for item in key[stem].get("items", [])
        if item.get("payable")
    ]
    assert sum(Decimal(str(i["amount"])) for i in payable) == Decimal("24430")
    grant = key["06_host_grant_award"]["credits"][0]
    assert Decimal(str(grant["amount"])) == Decimal("-2000")
    expected_items = [o for stem in STEMS for o in _expected(stem)["proposed_obligations"]]
    assert len(expected_items) == len(payable) == 5
    assert sum(Decimal(o["gross_amount"]) for o in expected_items) == Decimal("24430")
