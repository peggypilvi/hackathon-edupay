from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.modules.documents import models as documents
from app.modules.funding.schemas import AccountCreate
from app.modules.funding.service import _bump, create_account, options, select_option
from app.modules.fx.models import FxPlan
from app.modules.fx.service import compute_plans, save_plans
from app.modules.huanan import quotes
from app.modules.huanan.confirmation import ConfirmationRequest, ConfirmedMockTransaction
from app.modules.huanan.draft_inputs import load_draft_inputs
from app.modules.huanan.draft_policy import DraftRejected, prepare_mock_draft
from app.modules.huanan.draft_router import get_transactions
from app.modules.huanan.draft_store import PostgresDraftStore, PostgresUserDrafts, metadata
from app.shared.models import User


@pytest.fixture
def workspace(monkeypatch):
    class DemoClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 2, tzinfo=tz)

    now = DemoClock.now(timezone.utc)
    monkeypatch.setattr(quotes, "datetime", DemoClock)
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            user = User(id=uuid4(), customer_status="huanan_linked", is_mock=True)
            guest = User(id=uuid4(), customer_status="guest", is_mock=True)
            other = User(id=uuid4(), customer_status="huanan_linked", is_mock=True)
            document = documents.Document(
                id=uuid4(), user_id=user.id, filename="synthetic.pdf",
                mime_type="application/pdf", storage_ref="mock", content_hash="mock",
                extraction_status="confirmed",
            )
            obligation = documents.PaymentObligation(
                id=uuid4(), user_id=user.id, name="Synthetic Tuition", currency="USD",
                gross_amount=Decimal("1000"), due_date=date(2099, 6, 1),
                allowed_methods=["wire"], reference_no="DEMO-01",
                source_document_ids=[str(document.id)], source_key="mock-tuition",
                recipient_details={
                    "recipient_name": "Synthetic University", "recipient_bank_code": "DEMO",
                    "account_number": "0000000000",
                },
            )
            db.add_all([user, guest, other, document, obligation])
            db.commit()
            create_account(db, user.id, AccountCreate(
                bank_code="MOCK", currency="TWD", balance="100000",
            ))
            result = options(db, user.id, str(obligation.id), partner_offers=True)
            option = next(item for item in result["eligible_options"] if item["offer_applied"])
            select_option(db, user.id, str(obligation.id), option["id"], result["revision"])
            # B 新增帳戶、選定方案都會觸發 C 重規劃並存計畫；這裡要從「尚無換匯計畫」開始
            db.execute(delete(FxPlan).where(FxPlan.user_id == user.id))
            db.commit()
            yield db, user, guest, other, obligation, option, now
    finally:
        engine.dispose()


def test_h3_matches_confirmed_wires_and_limits_visibility(workspace):
    db, user, guest, other, obligation, option, now = workspace
    metadata.create_all(db.get_bind())
    store = PostgresDraftStore(sessionmaker(db.get_bind()))
    save_plans(db, user.id, None, compute_plans(db, user.id))
    db.commit()
    inputs = load_draft_inputs(db, user, obligation.id, option["id"], now=now)
    draft = prepare_mock_draft(
        inputs.snapshot, linked=True, expected_revision=inputs.snapshot.revision,
        available_twd=inputs.available_twd, now=now, requires_extra_confirmation=True,
    )
    drafts = PostgresUserDrafts(db, user.id)
    draft_id = drafts.add_draft(draft)
    db.commit()
    assert get_transactions(Response(), user, store).data == []

    request = ConfirmationRequest(draft_id, str(draft_id), inputs.snapshot.revision, True, True)
    drafts.save_confirmation(ConfirmedMockTransaction(request, draft.snapshot, now))
    db.commit()
    response = Response()
    progress, = get_transactions(response, user, store).data
    assert response.headers["Cache-Control"] == "no-store"
    assert progress.transfer_status == "sent_mock" and progress.receipt_status == "pending"
    serialized_amount = progress.model_dump(mode="json")["amount"]
    assert isinstance(serialized_amount, str) and Decimal(serialized_amount) == Decimal("1000")
    assert get_transactions(Response(), other, store).data == []
    with pytest.raises(HTTPException) as denied:
        get_transactions(Response(), guest, store)
    assert denied.value.status_code == 403

    obligation.status = "received"
    db.commit()
    assert get_transactions(Response(), user, store).data[0].receipt_status == "received"

    for field, value in (("reference_no", "CHANGED"), ("gross_amount", Decimal("1100")), ("currency", "EUR")):
        previous = getattr(obligation, field)
        setattr(obligation, field, value)
        db.commit()
        assert get_transactions(Response(), user, store).data[0].receipt_status == "needs_review"
        setattr(obligation, field, previous)
        db.commit()


def test_builds_a_b_c_snapshot_and_detects_recipient_account_change(workspace):
    db, user, _, _, obligation, option, now = workspace
    first_plan = save_plans(db, user.id, None, compute_plans(db, user.id))[0]
    db.commit()
    inputs = load_draft_inputs(db, user, obligation.id, option["id"], now=now)
    snapshot = inputs.snapshot
    assert snapshot.amount == Decimal("1000")
    assert snapshot.new_cash_twd == Decimal(option["new_cash_twd"])
    assert snapshot.fx_plan_id == str(first_plan.id)
    assert snapshot.fx_plan_revision == snapshot.revision
    assert snapshot.payment_reference == "DEMO-01"
    assert "0000000000" not in repr(snapshot)
    assert inputs.available_twd == Decimal("100000")
    assert prepare_mock_draft(
        snapshot, linked=inputs.linked, expected_revision=snapshot.revision,
        available_twd=inputs.available_twd, now=now, requires_extra_confirmation=True,
    ).snapshot == snapshot

    obligation.recipient_details = {**obligation.recipient_details, "account_number": "0000000001"}
    db.commit()
    latest = load_draft_inputs(db, user, obligation.id, option["id"], now=now).snapshot
    assert latest.recipient_account_digest != snapshot.recipient_account_digest


def test_blocks_guest_other_user_wrong_or_stale_option_and_missing_plan(workspace):
    db, user, guest, other, obligation, option, now = workspace
    for actor, option_id, clock, code in (
        (guest, option["id"], now, "HUANAN_NOT_LINKED"),
        (other, option["id"], now, "OBLIGATION_NOT_FOUND"),
        (user, "wrong-option", now, "HUANAN_OPTION_NOT_SELECTED"),
        (user, option["id"], quotes.OFFER_END, "QUOTE_EXPIRED"),
        (user, option["id"], now, "FX_PLAN_REQUIRED"),
    ):
        with pytest.raises(DraftRejected, match=f"^{code}$"):
            load_draft_inputs(db, actor, obligation.id, option_id, now=clock)

    # B 新增帳戶後會重新驗證已選方案（refresh_selections）；同一方案仍可用就沿用，不會變成過期
    create_account(db, user.id, AccountCreate(bank_code="MOCK", currency="TWD", balance="100"))
    db.execute(delete(FxPlan).where(FxPlan.user_id == user.id))
    db.commit()
    with pytest.raises(DraftRejected, match="^FX_PLAN_REQUIRED$"):
        load_draft_inputs(db, user, obligation.id, option["id"], now=now)

    # 資金版本變了但選擇快照還沒更新（例如另一個請求剛改了資金）→ 視為過期
    _bump(db, user.id)
    db.commit()
    with pytest.raises(DraftRejected, match="^STALE_SELECTION$"):
        load_draft_inputs(db, user, obligation.id, option["id"], now=now)
