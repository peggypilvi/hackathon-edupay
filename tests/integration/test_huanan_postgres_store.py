"""Opt-in tests against an isolated PostgreSQL instance."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.modules.huanan.confirmation import ConfirmationInputs, ConfirmationRequest, confirm_mock_draft
from app.modules.huanan.draft_policy import DraftRejected, MockDraft, RemittanceSnapshot
from app.modules.huanan.draft_store import PostgresDraftStore, PostgresUserDrafts, confirmation_rows, metadata


@pytest.fixture
def workspace():
    url = os.getenv("EDUPAY_H2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set EDUPAY_H2_TEST_DATABASE_URL to an isolated PostgreSQL instance.")
    engine = create_engine(url)
    if engine.dialect.name != "postgresql":
        engine.dispose()
        pytest.fail("H2 concurrency tests require PostgreSQL.")
    schema = "h2_test_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    try:
        metadata.create_all(isolated)
        sessions = sessionmaker(isolated)
        store = PostgresDraftStore(sessions)
        user = uuid4()
        clock = datetime.now(timezone.utc)
        snapshot = RemittanceSnapshot(
            "tuition", "mock-wire", 2, "USD", Decimal("1000.25"), Decimal("32650"),
            clock + timedelta(hours=1), "Synthetic school", "DEMO", "TUITION",
            ("demo-document",), True,
        )
        with store.locked_user(user) as drafts:
            draft_id = drafts.add_draft(MockDraft(snapshot, True))
        request = ConfirmationRequest(draft_id, "mock-key", 2, True, True)
        yield store, sessions, user, clock, snapshot, request
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def test_concurrent_same_key_returns_original_and_keeps_one_row(workspace):
    store, sessions, user, clock, snapshot, request = workspace
    simultaneous = Barrier(2, timeout=5)
    loads = []

    def load(drafts, previously_saved):
        assert previously_saved == snapshot
        loads.append(previously_saved)
        return ConfirmationInputs(snapshot, True, Decimal("50000"))

    def submit():
        simultaneous.wait()
        return confirm_mock_draft(store, user, request, load_inputs=load, clock=lambda: clock)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = (pool.submit(submit) for _ in range(2))
        assert first.result(timeout=10) == replay.result(timeout=10)
    assert loads == [snapshot]
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(confirmation_rows)) == 1
    with pytest.raises(DraftRejected, match="^IDEMPOTENCY_CONFLICT$"):
        confirm_mock_draft(store, user, replace(request, reviewed=False),
                           load_inputs=load, clock=lambda: clock)
    with pytest.raises(DraftRejected, match="^DRAFT_ALREADY_CONFIRMED$"):
        confirm_mock_draft(store, user, replace(request, idempotency_key="new-key"),
                           load_inputs=load, clock=lambda: clock)
    with pytest.raises(DraftRejected, match="^DRAFT_NOT_FOUND$"):
        confirm_mock_draft(store, uuid4(), request, load_inputs=load, clock=lambda: clock)


def test_write_failure_rolls_back_confirmation_and_allows_retry(workspace, monkeypatch):
    store, sessions, user, clock, snapshot, request = workspace
    save = PostgresUserDrafts.save_confirmation

    def save_then_fail(drafts, transaction):
        save(drafts, transaction)
        raise RuntimeError("simulated failure after insert")

    def load(drafts, previously_saved):
        return ConfirmationInputs(snapshot, True, Decimal("50000"))

    with monkeypatch.context() as patches:
        patches.setattr(PostgresUserDrafts, "save_confirmation", save_then_fail)
        with pytest.raises(RuntimeError, match="simulated failure"):
            confirm_mock_draft(store, user, request, load_inputs=load, clock=lambda: clock)

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(confirmation_rows)) == 0
    assert confirm_mock_draft(store, user, request, load_inputs=load, clock=lambda: clock).is_mock


@pytest.mark.parametrize("deduction_first", [False, True], ids=["h2-first", "deduction-first"])
def test_application_service_serializes_h2_and_deduction_updates(workspace, monkeypatch, deduction_first):
    from datetime import date

    from sqlalchemy.exc import DBAPIError

    from app.core.database import Base
    from app.modules.documents.models import Deduction, Document, PaymentObligation
    from app.modules.funding.models import FundingRevision
    from app.modules.funding.schemas import AccountCreate
    from app.modules.funding.service import create_account, options, select_option
    from app.modules.fx.service import compute_plans, save_plans
    from app.modules.huanan import draft_service, quotes
    from app.modules.payments.service import update_deduction
    from app.shared.models import User

    store, sessions, user, _, _, _ = workspace

    class DemoClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 2, tzinfo=tz)

    monkeypatch.setattr(quotes, "datetime", DemoClock)
    now = DemoClock.now(timezone.utc)

    def clock():
        return now

    Base.metadata.create_all(sessions.kw["bind"])
    obligation_id, document_id, deduction_id = uuid4(), uuid4(), uuid4()
    with sessions() as db:
        db.add(User(id=user, customer_status="huanan_linked", is_mock=True))
        db.flush()
        db.add(Document(
            id=document_id, user_id=user, filename="synthetic.pdf", mime_type="application/pdf",
            storage_ref="mock", content_hash="demo", extraction_status="confirmed",
        ))
        db.add(PaymentObligation(
            id=obligation_id, user_id=user, name="Synthetic Tuition", currency="USD",
            gross_amount=Decimal("1000"), due_date=date(2099, 6, 1), allowed_methods=["wire"],
            reference_no="DEMO-01", source_document_ids=[str(document_id)], source_key="demo",
            recipient_details={
                "recipient_name": "Synthetic School", "recipient_bank_code": "DEMO",
                "account_number": "0000000000",
            },
        ))
        db.commit()
        db.add(Deduction(
            id=deduction_id, user_id=user, obligation_id=obligation_id, amount=Decimal("100"),
            currency="USD", effective_status="pending_review", source_key="demo-award",
        ))
        db.commit()
        create_account(db, user, AccountCreate(bank_code="MOCK", currency="TWD", balance="100000"))
        comparison = options(db, user, str(obligation_id), partner_offers=True)
        option_id = next(item["id"] for item in comparison["eligible_options"] if item["offer_applied"])
        revision = comparison["revision"]
        select_option(db, user, str(obligation_id), option_id, revision)
        save_plans(db, user, None, compute_plans(db, user))
        db.commit()

    def create():
        return draft_service.create_huanan_draft(
            store, user, obligation_id, option_id, expected_revision=revision,
            requires_extra_confirmation=True, clock=clock,
        )

    draft_id, draft = create()
    stale_id, _ = create()
    request = ConfirmationRequest(draft_id, "real-db-mock-key", revision, True, True)

    def confirm_deduction(db):
        return update_deduction(
            db, user_id=user, deduction_id=deduction_id, expected_revision=draft.snapshot.obligation_revision,
            changes={"effective_status": "confirmed"},
        )

    if deduction_first:
        with sessions() as db:
            edited = confirm_deduction(db)
            assert edited["obligation"]["net_amount"] == "900"
        with pytest.raises(DraftRejected, match="^STALE_SELECTION$"):
            draft_service.confirm_huanan_draft(store, user, request, clock=clock)
        with sessions() as db:
            assert db.scalar(select(func.count()).select_from(confirmation_rows)) == 0
        return

    load = draft_service.load_draft_inputs
    observed_locks = []

    def load_with_probe(*args, **kwargs):
        inputs = load(*args, **kwargs)
        if kwargs.get("for_confirmation"):
            with sessions() as concurrent:
                with pytest.raises(DBAPIError) as error:
                    concurrent.execute(select(FundingRevision).where(
                        FundingRevision.user_id == user,
                    ).with_for_update(nowait=True))
                assert error.value.orig.sqlstate == "55P03"
            with sessions() as concurrent:
                concurrent.execute(text("SET LOCAL lock_timeout = '300ms'"))
                with pytest.raises(DBAPIError) as error:
                    confirm_deduction(concurrent)
                assert error.value.orig.sqlstate == "55P03"
            observed_locks.append(True)
        return inputs

    monkeypatch.setattr(draft_service, "load_draft_inputs", load_with_probe)
    confirmed = draft_service.confirm_huanan_draft(store, user, request, clock=clock)
    assert confirmed.snapshot == draft.snapshot
    assert observed_locks == [True]
    assert draft_service.confirm_huanan_draft(store, user, request, clock=clock) == confirmed

    with sessions() as db:
        create_account(db, user, AccountCreate(bank_code="MOCK", currency="TWD", balance="100"))
    stale = replace(request, draft_id=stale_id, idempotency_key="stale-key")
    with pytest.raises(DraftRejected, match="^DRAFT_CHANGED$"):
        draft_service.confirm_huanan_draft(store, user, stale, clock=clock)
    with sessions() as db:
        edited = confirm_deduction(db)
        assert edited["obligation"]["net_amount"] == "900"


def test_http_flow_import_select_plan_review_confirm_and_retry(workspace, monkeypatch):
    import json
    from functools import partial

    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import Base, database_session
    from app.main import app
    from app.modules.agent.router import router as agent_router
    from app.modules.documents.router import router as document_router
    from app.modules.funding.router import router as funding_router
    from app.modules.huanan import draft_router, draft_service, quotes
    from app.modules.huanan.session import attach_session_user, router as session_router

    store, sessions, *_ = workspace
    Base.metadata.create_all(sessions.kw["bind"])
    monkeypatch.setenv("BEDROCK_MODE", "mock")
    monkeypatch.setenv("C_AGENT_LLM", "false")

    class DemoClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 2, tzinfo=tz)

    monkeypatch.setattr(quotes, "datetime", DemoClock)
    clock = partial(DemoClock.now, timezone.utc)
    monkeypatch.setattr(draft_router, "create_huanan_draft",
                        partial(draft_service.create_huanan_draft, clock=clock))
    monkeypatch.setattr(draft_router, "confirm_huanan_draft",
                        partial(draft_service.confirm_huanan_draft, clock=clock))

    def database():
        with sessions() as db:
            yield db

    isolated = FastAPI(exception_handlers=app.exception_handlers)
    isolated.include_router(session_router, prefix="/api/v1")
    isolated.include_router(draft_router.router, prefix="/api/v1")
    for router in (document_router, funding_router, agent_router):
        isolated.include_router(router, dependencies=[Depends(attach_session_user)])
    isolated.dependency_overrides[database_session] = database
    isolated.dependency_overrides[draft_router.get_draft_store] = lambda: store

    with TestClient(isolated) as browser, TestClient(isolated) as other:
        assert browser.get("/api/v1/session").json()["data"]["customer_status"] == "guest"
        assert other.get("/api/v1/session").status_code == 200
        assert other.post("/api/v1/demo/link-huanan", json={"consent": True}).status_code == 200

        import_response = browser.post(
            "/api/v1/documents/import",
            files={"files": ("synthetic.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
            data={"manual": json.dumps({"proposed_obligations": [{
                "name": "Synthetic tuition", "currency": "USD", "gross_amount": "1000",
                "due_date": "2099-07-15", "allowed_methods": ["wire"], "reference_no": "DEMO-01",
                "recipient_details": {"recipient_name": "Synthetic University",
                                      "recipient_bank_code": "DEMO", "account_number": "0000000000"},
            }]})},
        )
        assert import_response.status_code == 200, import_response.json()
        extracted = import_response.json()["data"]
        confirmed_import = browser.post(f"/api/v1/documents/{extracted['extraction_id']}/confirm", json={
            "expected_revision": import_response.json()["revision"],
            **{key: extracted[key] for key in ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")},
        })
        assert confirmed_import.status_code == 200, confirmed_import.json()
        obligation_id = confirmed_import.json()["data"]["obligations"][0]["id"]

        draft_path = "/api/v1/huanan/drafts"
        assert browser.post(draft_path, json={
            "obligation_id": obligation_id, "option_id": "unused", "expected_revision": 1,
        }).status_code == 403
        assert browser.post("/api/v1/demo/link-huanan", json={"consent": True}).status_code == 200
        account = {"bank_code": "MOCK", "currency": "TWD", "balance": "100000"}
        funded = browser.post("/api/v1/accounts", json=account)
        assert funded.status_code == 201, funded.json()
        assert funded.json()["data"]["plan_update"]["status"] == "updated"

        payment_path = f"/api/v1/obligations/{obligation_id}"
        comparison = browser.get(payment_path + "/options").json()
        option = next(item for item in comparison["data"]["eligible_options"] if item["offer_applied"])
        revision = comparison["revision"]
        selected = browser.put(payment_path + "/selected-option", json={
            "option_id": option["id"], "expected_revision": revision,
        })
        assert selected.status_code == 200, selected.json()

        draft_request = {"obligation_id": obligation_id, "option_id": option["id"], "expected_revision": revision}
        created = browser.post(draft_path, json=draft_request)
        assert created.status_code == 200, created.json()
        draft = created.json()["data"]["draft"]
        assert Decimal(draft["amount"]) == Decimal("1000")
        assert draft["payment_reference"] == "DEMO-01"
        assert "0000000000" not in created.text

        second = browser.post(draft_path, json=draft_request)
        assert second.status_code == 200, second.json()
        second_id = second.json()["data"]["draft"]["id"]
        confirm_path = f"{draft_path}/{draft['id']}/confirm"
        confirmation = {"reviewed": True, "extra_confirmed": True,
                        "idempotency_key": draft["id"], "expected_revision": draft["plan_revision"]}
        assert other.post(confirm_path, json=confirmation).status_code == 404
        assert browser.post(confirm_path, json={**confirmation, "extra_confirmed": False}).status_code == 400
        first = browser.post(confirm_path, json=confirmation)
        assert first.status_code == 200, first.json()
        assert first.json()["data"]["status"] == "confirmed_mock"
        assert browser.post(confirm_path, json=confirmation).json() == first.json()

        rejected = browser.post(draft_path, json=draft_request)
        assert rejected.status_code == 409
        assert rejected.json()["error"]["code"] == "OBLIGATION_ALREADY_CONFIRMED"
        assert browser.post("/api/v1/accounts", json=account).status_code == 201
        stale = browser.post(f"{draft_path}/{second_id}/confirm", json={
            **confirmation, "idempotency_key": second_id,
        })
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "DRAFT_CHANGED"

    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(confirmation_rows)) == 1


def test_concurrent_different_drafts_of_one_obligation_store_only_one_confirmation(workspace):
    store, sessions, user, clock, snapshot, first = workspace
    with store.locked_user(user) as drafts:
        second = replace(first, draft_id=drafts.add_draft(MockDraft(snapshot, True)),
                         idempotency_key="second-key")
    simultaneous = Barrier(2, timeout=5)

    def submit(request):
        simultaneous.wait()
        try:
            return confirm_mock_draft(
                store, user, request, clock=lambda: clock,
                load_inputs=lambda drafts, saved: ConfirmationInputs(saved, True, Decimal("50000")),
            ).status
        except DraftRejected as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(submit, request) for request in (first, second)]
        assert sorted(task.result(timeout=10) for task in pending) == [
            "OBLIGATION_ALREADY_CONFIRMED", "confirmed_mock",
        ]
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(confirmation_rows)) == 1
