"""Ask C to re-plan after A's data has been committed (DECISIONS「A→C 文件確認後重規劃」).

Same contract as B's `funding.service._replan`: call C's public `agent.orchestrator.replan`
synchronously after commit; a failure never rolls back A's change, it is only reported back as
`plan_update.status = "failed"` so the page can point the user to the AI notifications page.
"""

import logging
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

DONE_STATUSES = {"sent", "received"}


def request_replan(session: Session, user_id: UUID, event_type: str, *, event_id: str | None = None) -> dict:
    """Send one re-plan event. `event_id` is required for `document_confirmed` (the outbox event)."""
    from app.modules.agent.orchestrator import replan
    from app.modules.payments.service import current_user_revision, get_obligations

    # Nothing to plan without open obligations; do not create empty plans or notifications.
    if not any(o["status"] not in DONE_STATUSES for o in get_obligations(user_id, session)):
        return {"status": "skipped", "reason": "NO_OPEN_OBLIGATIONS"}
    event = {
        "event_id": event_id or str(uuid4()),
        "type": event_type,
        "expected_revision": current_user_revision(session, user_id),
    }
    try:
        result = replan(session, user_id, event)
    except Exception as error:  # noqa: BLE001  A's change is committed; re-plan failure is only reported
        session.rollback()
        code = (
            error.detail.get("code")
            if isinstance(error, HTTPException) and isinstance(error.detail, dict)
            else type(error).__name__
        )
        logger.warning("%s replan failed user=%s code=%s", event_type, user_id, code)
        return {"status": "failed", "event_id": event["event_id"], "error_code": code}
    return {
        "status": "updated",
        "event_id": event["event_id"],
        "run_id": result.get("run_id"),
        "changed_fields": result.get("changed_fields", []),
    }


def replan_after_document_confirmed(session: Session, user_id: UUID, event_id: str | None) -> dict:
    """Re-plan for a confirmed import, only while its outbox event is still pending.

    A repeated confirmation returns the same `event_id`; once C has processed it the event is no
    longer pending, so it is skipped instead of being reported as a failure.
    """
    from app.modules.documents.service import get_pending_document_events

    if event_id is None:
        return {"status": "skipped", "reason": "NO_CHANGES"}
    if event_id not in {item["event_id"] for item in get_pending_document_events(user_id, session)}:
        return {"status": "skipped", "reason": "ALREADY_PROCESSED", "event_id": event_id}
    return request_replan(session, user_id, "document_confirmed", event_id=event_id)
