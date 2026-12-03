"""Opt-in: A's document confirmation waits for the obligation row lock H2 holds (PostgreSQL only).

SQLite ignores `FOR UPDATE`, so the regular suite cannot see the lock. Set
EDUPAY_H2_TEST_DATABASE_URL to an isolated PostgreSQL instance (same variable as D's H2 tests).
"""

import json
import os
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.database import Base, database_session
from app.main import app
from app.modules.documents import router as documents_router
from app.modules.documents.auth import require_user_id
from app.modules.payments.service import lock_obligation
from app.shared.models import User


@pytest.fixture
def pg_api(monkeypatch):
    url = os.getenv("EDUPAY_H2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set EDUPAY_H2_TEST_DATABASE_URL to an isolated PostgreSQL instance.")
    engine = create_engine(url)
    if engine.dialect.name != "postgresql":
        engine.dispose()
        pytest.fail("Row lock tests require PostgreSQL.")
    schema = "a_lock_test_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    monkeypatch.setattr(documents_router, "replan_after_document_confirmed",
                        lambda *_args: {"status": "skipped", "reason": "DISABLED_IN_TEST"})
    try:
        Base.metadata.create_all(isolated)
        user_id = uuid4()
        with Session(isolated) as session:
            session.add(User(id=user_id, customer_status="guest", is_mock=True))
            session.commit()

        def override_session():
            with Session(isolated) as session:
                # Fail fast instead of hanging when the row is locked by someone else.
                session.execute(text("SET lock_timeout = '300ms'"))
                yield session

        app.dependency_overrides[require_user_id] = lambda: user_id
        app.dependency_overrides[database_session] = override_session
        with TestClient(app) as client:
            yield client, isolated, user_id
    finally:
        app.dependency_overrides.clear()
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def _import(client, form):
    response = client.post("/api/v1/documents/import", data={"manual": json.dumps(form)})
    assert response.status_code == 200, response.text
    return response


def _confirm(client, imported, *, deduction_status="confirmed"):
    review = imported.json()["data"]
    return client.post(f"/api/v1/documents/{review['extraction_id']}/confirm", json={
        "expected_revision": imported.json()["revision"],
        "proposed_obligations": review["proposed_obligations"],
        "deductions": [dict(item, effective_status=deduction_status) for item in review["deductions"]],
        "incomes": review["incomes"],
        "excluded": review["excluded"],
        "evidence": review["evidence"],
    })


TUITION = {"name": "Tuition", "payee": "Synthetic University", "currency": "USD",
           "gross_amount": "16830", "due_date": "2027-07-15", "allowed_methods": ["wire"]}


def _bill_with_award(obligation_ref: str) -> dict:
    return {"proposed_obligations": [dict(TUITION, id=obligation_ref)],
            "deductions": [{"id": str(uuid4()), "obligation_id": obligation_ref, "amount": "2000",
                            "currency": "USD", "condition": "Award pending approval",
                            "effective_status": "pending_review"}]}


def _blocked_then_applied(client, engine, user_id, obligation, later, net_after):
    with Session(engine) as holder:  # stands in for an H2 confirmation in progress
        assert lock_obligation(holder, user_id, UUID(obligation["id"])) is not None
        with pytest.raises(OperationalError, match="lock timeout"):
            _confirm(client, later)
        holder.rollback()
    # Once the lock is released the same confirmation goes through and re-versions the obligation.
    assert _confirm(client, later).status_code == 200
    [after] = client.get("/api/v1/obligations").json()["data"]
    assert Decimal(after["net_amount"]) == Decimal(net_after)
    assert after["revision"] == obligation["revision"] + 1


def test_new_deduction_waits_for_the_h2_obligation_lock(pg_api):
    client, engine, user_id = pg_api
    assert _confirm(client, _import(client, {"proposed_obligations": [dict(TUITION, id=str(uuid4()))]})
                    ).status_code == 200
    [obligation] = client.get("/api/v1/obligations").json()["data"]
    later = _import(client, {"deductions": [{
        "id": str(uuid4()), "obligation_id": obligation["id"], "amount": "300", "currency": "USD",
        "effective_status": "confirmed"}]})
    _blocked_then_applied(client, engine, user_id, obligation, later, "16530")


def test_confirming_an_existing_deduction_waits_for_the_h2_obligation_lock(pg_api):
    """The award was pending; re-confirming the same bill with it approved changes only the
    deduction row, so without an explicit obligation lock nothing would make it wait."""
    client, engine, user_id = pg_api
    ref = str(uuid4())
    assert _confirm(client, _import(client, _bill_with_award(ref)),
                    deduction_status="pending_review").status_code == 200
    [obligation] = client.get("/api/v1/obligations").json()["data"]
    assert obligation["net_amount"] == "16830"
    later = _import(client, _bill_with_award(ref))
    _blocked_then_applied(client, engine, user_id, obligation, later, "14830")


def test_delete_with_deductions_and_a_selected_option_passes_foreign_keys(pg_api):
    """PostgreSQL enforces the deduction and B selection foreign keys that SQLite skips."""
    from app.modules.documents.models import Deduction, UserRevision
    from app.modules.funding.models import PaymentSelection

    client, engine, user_id = pg_api
    ref = str(uuid4())
    assert _confirm(client, _import(client, _bill_with_award(ref))).status_code == 200
    [obligation] = client.get("/api/v1/obligations").json()["data"]
    with Session(engine) as session:
        session.add(PaymentSelection(
            user_id=user_id, obligation_id=UUID(obligation["id"]), option_id="card:synthetic",
            method="card", provider="synthetic-card", cost_twd=Decimal("500"),
            new_cash_twd=Decimal("500"), arrival_business_days=1, latest_send_date="2027-07-14",
            offer_applied=False, option={}, plan_revision=session.get(UserRevision, user_id).revision,
            funding_revision=1))
        session.commit()

    deleted = client.delete(f"/api/v1/obligations/{obligation['id']}?expected_revision={obligation['revision']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["selection_cleared"] is True
    with Session(engine) as session:
        assert session.query(Deduction).filter_by(user_id=user_id).count() == 0
        assert session.query(PaymentSelection).filter_by(user_id=user_id).count() == 0
    assert client.get("/api/v1/obligations").json()["data"] == []


def test_deduction_edit_waits_for_the_h2_obligation_lock(pg_api):
    client, engine, user_id = pg_api
    ref = str(uuid4())
    assert _confirm(client, _import(client, _bill_with_award(ref)),
                    deduction_status="pending_review").status_code == 200
    [obligation] = client.get("/api/v1/obligations").json()["data"]
    [award] = client.get("/api/v1/deductions").json()["data"]
    body = {"expected_revision": obligation["revision"], "effective_status": "confirmed"}
    with Session(engine) as holder:  # stands in for an H2 confirmation in progress
        assert lock_obligation(holder, user_id, UUID(obligation["id"])) is not None
        with pytest.raises(OperationalError, match="lock timeout"):
            client.patch(f"/api/v1/deductions/{award['id']}", json=body)
        holder.rollback()
    edited = client.patch(f"/api/v1/deductions/{award['id']}", json=body)
    assert edited.status_code == 200, edited.text
    assert edited.json()["data"]["obligation"]["net_amount"] == "14830"
