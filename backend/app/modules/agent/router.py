"""C｜F7 API：重規劃、待處理文件事件、通知。"""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.modules.agent import orchestrator
from app.modules.agent.models import AgentRun, Notification
from app.modules.fx.auth import require_user_id
from app.modules.fx.schemas import PendingRequest, ReplanRequest
from app.shared.contracts import Envelope

router = APIRouter(prefix="/api/v1", tags=["agent"])


def _revision(session: Session, user_id: UUID) -> int:
    from app.modules.payments.service import current_user_revision
    return current_user_revision(session, user_id)


@router.post("/agent/replan")
def post_replan(payload: ReplanRequest, user_id: UUID = Depends(require_user_id),
                session: Session = Depends(database_session)) -> Envelope[dict]:
    data = orchestrator.replan(session, user_id, payload.model_dump())
    return Envelope(data=data, revision=data["revision"])


@router.post("/agent/replan/pending")
def post_replan_pending(payload: PendingRequest | None = None, user_id: UUID = Depends(require_user_id),
                        session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    """處理（或重試）A 尚未處理的文件事件。"""
    results = orchestrator.process_pending_documents(
        session, user_id, payload.risk_profile if payload else None)
    return Envelope(data=results, revision=_revision(session, user_id))


@router.get("/agent/runs")
def get_runs(user_id: UUID = Depends(require_user_id),
             session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    rows = session.scalars(select(AgentRun).where(AgentRun.user_id == user_id)
                           .order_by(AgentRun.created_at.desc()).limit(20)).all()
    return Envelope(data=[{"id": str(r.id), "event_id": r.event_id, "event_type": r.event_type,
                           "revision": r.revision, "status": r.status, "tool_names": r.tool_names,
                           "error_code": r.error_code, "attempts": r.attempts, "reasoner": r.reasoner,
                           "created_at": r.created_at.isoformat() if r.created_at else None}
                          for r in rows], revision=_revision(session, user_id))


@router.get("/notifications")
def get_notifications(user_id: UUID = Depends(require_user_id),
                      session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    rows = session.scalars(select(Notification).where(Notification.user_id == user_id)
                           .order_by(Notification.created_at.desc(), Notification.id).limit(50)).all()
    return Envelope(data=[orchestrator.serialize_notification(r) for r in rows],
                    revision=_revision(session, user_id))


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: UUID, user_id: UUID = Depends(require_user_id),
              session: Session = Depends(database_session)) -> Envelope[dict]:
    row = session.get(Notification, notification_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Notification not found."})
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        session.commit()
    return Envelope(data=orchestrator.serialize_notification(row), revision=_revision(session, user_id))
