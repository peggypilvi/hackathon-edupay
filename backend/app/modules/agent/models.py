"""C 的資料表：notifications、agent_runs（欄位依 docs/DATA.md，另加少量實作欄位）。"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AgentRun(Base):
    """一次重規劃。同一使用者的同一 event_id 只會有一列（去重）；失敗的可重試。"""

    __tablename__ = "agent_runs"
    __table_args__ = (UniqueConstraint("user_id", "event_id", name="uq_agent_run_event"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    event_id: Mapped[str] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(40))
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # running/completed/failed
    tool_names: Mapped[list[str]] = mapped_column(JSON, default=list)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    reasoner: Mapped[str] = mapped_column(String(40), default="deterministic")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    event_id: Mapped[str] = mapped_column(String(64))
    type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(120))
    old_summary: Mapped[str] = mapped_column(String(500))
    new_summary: Mapped[str] = mapped_column(String(500))
    action: Mapped[str] = mapped_column(String(500))
    explanation: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    changes: Mapped[list[dict]] = mapped_column(JSON, default=list)
    severity: Mapped[str] = mapped_column(String(16), default="info")  # info/warning
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revision: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
