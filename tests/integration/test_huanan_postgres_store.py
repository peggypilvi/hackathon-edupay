"""Opt-in tests against an isolated PostgreSQL instance."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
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


def test_application_service_locks_funding_and_rejects_later_funding_revision(workspace, monkeypatch):
    from datetime import date

    from sqlalchemy.exc import DBAPIError

    from app.core.database import Base
    from app.modules.documents.models import Document, PaymentObligation
    from app.modules.funding.models import FundingRevision
    from app.modules.funding.schemas import AccountCreate
    from app.modules.funding.service import create_account, options, select_option
    from app.modules.fx.service import compute_plans, save_plans
    from app.modules.huanan import draft_service, quotes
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
    obligation_id, document_id = uuid4(), uuid4()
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
    request = ConfirmationRequest(draft_id, "real-db-mock-key", revision, True, True)
    load = draft_service.load_draft_inputs
    observed_locks = []

    def load_with_probe(*args, **kwargs):
        inputs = load(*args, **kwargs)
        if kwargs.get("lock_funding"):
            with sessions() as concurrent:
                with pytest.raises(DBAPIError) as error:
                    concurrent.execute(select(FundingRevision).where(
                        FundingRevision.user_id == user,
                    ).with_for_update(nowait=True))
                assert error.value.orig.sqlstate == "55P03"
                observed_locks.append(True)
        return inputs

    monkeypatch.setattr(draft_service, "load_draft_inputs", load_with_probe)
    confirmed = draft_service.confirm_huanan_draft(store, user, request, clock=clock)
    assert confirmed.snapshot == draft.snapshot
    assert observed_locks == [True]
    assert draft_service.confirm_huanan_draft(store, user, request, clock=clock) == confirmed

    stale_id, _ = create()
    with sessions() as db:
        create_account(db, user, AccountCreate(bank_code="MOCK", currency="TWD", balance="100"))
    stale = replace(request, draft_id=stale_id, idempotency_key="stale-key")
    with pytest.raises(DraftRejected, match="^STALE_SELECTION$"):
        draft_service.confirm_huanan_draft(store, user, stale, clock=clock)
