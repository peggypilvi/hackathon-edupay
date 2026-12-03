from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.modules.documents.auth import require_user_id
from app.modules.documents.schemas import (
    UpdateDeductionRequest,
    UpdateIncomeRequest,
    UpdateObligationRequest,
    UpdateObligationStatusRequest,
)
from app.modules.payments.planning import request_replan
from app.modules.payments.service import (
    current_user_revision,
    delete_deduction,
    delete_income,
    delete_obligation,
    get_deductions,
    get_incomes,
    get_obligations,
    update_deduction,
    update_income,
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


# --- Single deductions and incomes (DECISIONS「A 新增：編輯與刪除單筆抵扣與收入」) ---------------
# C has no event for these yet; `obligation_edited` is the closest, as for deleting an obligation.


@router.get("/deductions")
def list_deductions(
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[list[dict]]:
    return Envelope(data=get_deductions(user_id, session), revision=current_user_revision(session, user_id))


@router.patch("/deductions/{deduction_id}")
def edit_deduction(
    deduction_id: UUID,
    payload: UpdateDeductionRequest,
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    result = update_deduction(
        session, user_id=user_id, deduction_id=deduction_id,
        changes=payload.model_dump(exclude={"expected_revision"}, exclude_unset=True),
        expected_revision=payload.expected_revision,
    )
    changed = result.pop("changed")
    plan_update = (request_replan(session, user_id, "obligation_edited") if changed
                   else {"status": "skipped", "reason": "NO_CHANGES"})
    return Envelope(data={**result, "plan_update": plan_update}, revision=result["obligation"]["revision"])


@router.delete("/deductions/{deduction_id}")
def remove_deduction(
    deduction_id: UUID,
    expected_revision: int = Query(..., ge=1),
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    result = delete_deduction(
        session, user_id=user_id, deduction_id=deduction_id, expected_revision=expected_revision
    )
    plan_update = request_replan(session, user_id, "obligation_edited")
    return Envelope(data={**result, "plan_update": plan_update}, revision=result["obligation"]["revision"])


@router.patch("/incomes/{income_id}")
def edit_income(
    income_id: UUID,
    payload: UpdateIncomeRequest,
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    result = update_income(
        session, user_id=user_id, income_id=income_id,
        changes=payload.model_dump(exclude={"expected_revision"}, exclude_unset=True),
        expected_revision=payload.expected_revision,
    )
    changed = result.pop("changed")
    plan_update = (request_replan(session, user_id, "obligation_edited") if changed
                   else {"status": "skipped", "reason": "NO_CHANGES"})
    return Envelope(data={**result, "plan_update": plan_update}, revision=current_user_revision(session, user_id))


@router.delete("/incomes/{income_id}")
def remove_income(
    income_id: UUID,
    expected_revision: int = Query(..., ge=1),
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    result = delete_income(session, user_id=user_id, income_id=income_id, expected_revision=expected_revision)
    plan_update = request_replan(session, user_id, "obligation_edited")
    return Envelope(data={**result, "plan_update": plan_update}, revision=current_user_revision(session, user_id))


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
