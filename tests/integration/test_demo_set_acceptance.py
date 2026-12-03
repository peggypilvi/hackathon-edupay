"""A 的 demo 文件組（fixtures/documents/demo_set，5 份英文繳費單與 1 份生活津貼通知）整體驗收。

不呼叫抽取模型：以 expected/demo_*.json 當手動草稿，走真實的匯入與確認 API，驗證款項數、
截止日、補助抵扣、收款資料與付款方式都會被保存，且不影響 B 01–06 的 22,430 驗收。
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app

DOCS = Path(__file__).resolve().parents[2] / "fixtures" / "documents"
STEMS = [
    "11_study_tour_statement",
    "12_orientation_invoice",
    "13_arrival_services_invoice",
    "14_document_courier_invoice",
    "15_bookstore_preorder_invoice",
    "16_living_stipend_letter",
]


def _expected(stem: str) -> dict:
    return json.loads((DOCS / "expected" / f"demo_{stem}.json").read_text(encoding="utf-8"))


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


def _confirm(client, draft_form: dict, *, confirm_deductions: bool, confirm_incomes: bool = False) -> None:
    imported = client.post("/api/v1/documents/import", data={"manual": json.dumps(draft_form)})
    assert imported.status_code == 200, imported.text
    draft = imported.json()["data"]
    body = {
        "expected_revision": imported.json()["revision"],
        **{k: draft[k] for k in ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")},
    }
    if confirm_deductions:
        for item in body["deductions"]:
            item["effective_status"] = "confirmed"
    if confirm_incomes:
        for item in body["incomes"]:
            item["status"] = "confirmed"
    confirmed = client.post(f"/api/v1/documents/{draft['extraction_id']}/confirm", json=body)
    assert confirmed.status_code == 200, confirmed.text


def _net_total(obligations: list[dict]) -> Decimal:
    return sum((Decimal(o["net_amount"]) for o in obligations), Decimal("0"))


def test_demo_bills_become_six_obligations_with_the_award_applied(client):
    for stem in STEMS:
        _confirm(client, _expected(stem), confirm_deductions=True)
    obligations = client.get("/api/v1/obligations").json()["data"]

    assert len(obligations) == 6  # one per payee and due date
    assert [o["due_date"] for o in obligations][0] == "2027-02-15"  # courier fee is the earliest
    assert _net_total(obligations) == Decimal("3485")  # 3,985 gross less the approved 500 award
    balance = next(o for o in obligations if o["due_date"] == "2027-09-01")  # balance 1,800 + materials 150
    assert Decimal(balance["gross_amount"]) == Decimal("1950") and Decimal(balance["net_amount"]) == Decimal("1450")

    tour = [o for o in obligations if o["reference_no"] == "GBST27-0415"]
    assert len(tour) == 2
    assert all(o["recipient_details"] == {
        "recipient_name": "Calloway Ridge University - College of Business",
        "recipient_bank_code": "CSFBUS00",
        "account_number": "0000-5521-3380",
    } for o in tour)
    assert all(o["source_document_ids"] == [] for o in tour)  # manual draft: no uploaded file in this test

    books = next(o for o in obligations if o["reference_no"] == "CS27-PO-55813")
    assert books["allowed_methods"] == ["wire", "card", "ach"]
    assert next(o for o in obligations if o["reference_no"] == "ELI-27-1183")["allowed_methods"] == ["third_party", "card"]
    incomes = client.get("/api/v1/incomes").json()["data"]
    assert [(i["amount"], i["expected_date"]) for i in incomes] == [("1200", "2027-09-15"), ("1200", "2027-11-15")]


def test_stipend_letter_adds_incomes_and_leaves_the_bills_alone(client):
    _confirm(client, _expected("11_study_tour_statement"), confirm_deductions=True)
    before = client.get("/api/v1/obligations").json()["data"]
    _confirm(client, _expected("16_living_stipend_letter"), confirm_deductions=True, confirm_incomes=True)
    assert client.get("/api/v1/obligations").json()["data"] == before  # not a deduction of the tour balance
    incomes = client.get("/api/v1/incomes").json()["data"]
    assert sum((Decimal(i["amount"]) for i in incomes), Decimal("0")) == Decimal("2400")
    assert {i["status"] for i in incomes} == {"confirmed"}
    second = next(i for i in incomes if i["expected_date"] == "2027-11-15")
    assert second["condition"]  # the enrolment condition is kept for the cash-flow view


def test_unconfirmed_award_leaves_the_balance_unchanged(client):
    _confirm(client, _expected("11_study_tour_statement"), confirm_deductions=False)
    balance = next(o for o in client.get("/api/v1/obligations").json()["data"] if o["due_date"] == "2027-09-01")
    assert Decimal(balance["net_amount"]) == Decimal("1950")


def test_traps_stay_out_of_the_payment_list(client):
    for stem in ("12_orientation_invoice", "13_arrival_services_invoice"):
        _confirm(client, _expected(stem), confirm_deductions=True)
    obligations = client.get("/api/v1/obligations").json()["data"]
    assert sorted(Decimal(o["gross_amount"]) for o in obligations) == [Decimal("445"), Decimal("650")]
    assert _net_total(obligations) == Decimal("1095")  # the 85 add-on and the 40 discount are not counted again
