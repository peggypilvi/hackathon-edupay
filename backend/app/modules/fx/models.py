"""C 的資料表：exchange_rates、fx_plans（欄位依 docs/DATA.md，另加少量實作欄位）。

notifications、agent_runs 在 app.modules.agent.models。
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, Numeric, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ExchangeRate(Base):
    """使用者可見的匯率紀錄。

    MVP 只存「示範匯率事件」（POST /demo/fx-event）產生的報價：user_id 必填，is_mock 永遠為 True。
    基準報價來自 fixtures/demo.json 或公開來源，不寫入資料表。
    """

    __tablename__ = "exchange_rates"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    event_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, unique=True)
    provider: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(24))  # demo_event
    currency: Mapped[str] = mapped_column(String(3))
    bid: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    ask: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_mock: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FxPlan(Base):
    """某次重規劃產生的換匯計畫（每個幣別一列）。最新一列＝目前計畫，舊列保留做比較。"""

    __tablename__ = "fx_plans"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    agent_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    currency: Mapped[str] = mapped_column(String(3))
    required_amount: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    steps: Mapped[list[dict]] = mapped_column(JSON, default=list)
    risk_profile: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int] = mapped_column(Integer)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rate: Mapped[dict] = mapped_column(JSON, default=dict)
    range: Mapped[dict] = mapped_column(JSON, default=dict)
    warnings: Mapped[list[dict]] = mapped_column(JSON, default=list)
    # 這份計畫依據的輸入摘要（各款項淨額、缺口），下一次重規劃用來產生「舊值 → 新值」
    inputs_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
