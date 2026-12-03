from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.modules.documents.auth import require_user_id
from app.modules.documents.schemas import UpdateObligationRequest, UpdateObligationStatusRequest
from app.modules.payments.planning import request_replan
from app.modules.payments.service import (
    current_user_revision,
    delete_obligation,
    get_incomes,
    get_obligations,
    update_obligation,
    update_obligation_status,
)
from app.shared.contracts import Envelope

router = APIRouter(prefix="/api/v1", tags=["payments"])


@router.get("/obligations")
def list_obligations(
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[list[dict]]:
    return Envelope(
        data=get_obligations(user_id, session),
        revision=current_user_revision(session, user_id),
    )


@router.get("/incomes")
def list_incomes(
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[list[dict]]:
    return Envelope(
        data=get_incomes(user_id, session),
        revision=current_user_revision(session, user_id),
    )


@router.patch("/obligations/{obligation_id}")
def edit_obligation(
    obligation_id: UUID,
    payload: UpdateObligationRequest,
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    changes = payload.model_dump(exclude={"expected_revision"}, exclude_unset=True)
    obligation = update_obligation(
        session,
        user_id=user_id,
        obligation_id=obligation_id,
        changes=changes,
        expected_revision=payload.expected_revision,
    )
    # Only a real change bumps the revision; an unchanged save must not create a plan run.
    if obligation["revision"] != payload.expected_revision:
        plan_update = request_replan(session, user_id, "obligation_edited")
    else:
        plan_update = {"status": "skipped", "reason": "NO_CHANGES"}
    return Envelope(data={**obligation, "plan_update": plan_update}, revision=obligation["revision"])


@router.delete("/obligations/{obligation_id}")
def remove_obligation(
    obligation_id: UUID,
    expected_revision: int = Query(..., ge=1),
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    removed = delete_obligation(
        session, user_id=user_id, obligation_id=obligation_id, expected_revision=expected_revision
    )
    # C has no deletion event yet; `obligation_edited` is the closest (DECISIONS「A 新增：刪除待繳款項」).
    plan_update = request_replan(session, user_id, "obligation_edited")
    return Envelope(
        data={**removed, "plan_update": plan_update},
        revision=current_user_revision(session, user_id),
    )


@router.patch("/obligations/{obligation_id}/status")
def change_obligation_status(
    obligation_id: UUID,
    payload: UpdateObligationStatusRequest,
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    obligation = update_obligation_status(
        session,
        user_id=user_id,
        obligation_id=obligation_id,
        status=payload.status,
        expected_revision=payload.expected_revision,
    )
    return Envelope(data=obligation, revision=obligation["revision"])
