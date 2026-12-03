"""B 的資料表：bank_connections、financial_accounts、funding_revisions、payment_selections、
bank_rate_snapshots、reference_source_checks（欄位依 docs/DATA.md）。"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint,
    Uuid, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class BankConnection(Base):
    __tablename__ = "bank_connections"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    bank_code: Mapped[str] = mapped_column(String(32))
    scope: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active/revoked/expired
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_mock: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class FinancialAccount(Base):
    __tablename__ = "financial_accounts"
    __table_args__ = (
        CheckConstraint("balance >= 0", name="ck_account_balance_nonneg"),
        # 跨行帳戶以 connection + external id 去重（DATA.md）
        UniqueConstraint("user_id", "connection_id", "external_id", name="uq_account_external"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    bank_code: Mapped[str] = mapped_column(String(32))
    type: Mapped[str] = mapped_column(String(16))  # deposit/fx_deposit/savings/credit_card
    currency: Mapped[str] = mapped_column(String(3))
    balance: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    available_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    connection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("bank_connections.id"), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(8))  # manual/mock
    nickname: Mapped[str | None] = mapped_column(String(80), nullable=True)
    as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    card_fee_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    card_reward_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    # 0007：手動帳戶細節
    bank_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # reference 銀行代號
    card_product_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    statement_day: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 結帳日（1–31）
    payment_due_day: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 繳款截止日
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # 定存起存日
    maturity_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # 定存到期日
    interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    auto_renew: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reserved_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)  # 保留不動用
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 0008：信用卡是否已開啟國外／網路交易（None＝未填）；外幣帳戶的平均買入成本（台幣／每單位外幣）
    foreign_txn_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    avg_cost_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class FundingRevision(Base):
    """每位使用者的資金版本：帳戶或連結有任何變動就 +1，讓 D 的草稿／C 的計畫能偵測資金已改變。"""

    __tablename__ = "funding_revisions"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)


class PaymentSelection(Base):
    """使用者為某筆款項選定的付款方案（伺服器重算後的快照）。

    A 用 arrival_business_days 算最晚匯出日；D 的 H2 以 option_id 取回同一份快照；B 現金流依 method 排月份。
    """

    __tablename__ = "payment_selections"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("payment_obligations.id"), primary_key=True)
    option_id: Mapped[str] = mapped_column(String(200))
    method: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(80))
    cost_twd: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    new_cash_twd: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    arrival_business_days: Mapped[int] = mapped_column(Integer)
    latest_send_date: Mapped[str] = mapped_column(String(10))
    offer_applied: Mapped[bool] = mapped_column(default=False)
    option: Mapped[dict] = mapped_column(JSON, default=dict)  # 完整方案快照（含費用明細）
    plan_revision: Mapped[int] = mapped_column(Integer)
    funding_revision: Mapped[int] = mapped_column(Integer)
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BankRateSnapshot(Base):
    """各銀行官網公開牌告匯率（即期／現鈔），每次抓取一筆；讀取時取每家每幣別最新一筆。"""

    __tablename__ = "bank_rate_snapshots"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    bank_id: Mapped[str] = mapped_column(String(32), index=True)
    currency: Mapped[str] = mapped_column(String(3))
    spot_buy: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    spot_sell: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    cash_buy: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    cash_sell: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    board_time: Mapped[str | None] = mapped_column(String(40), nullable=True)  # 銀行頁面上的掛牌時間
    source_url: Mapped[str] = mapped_column(String(300))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ReferenceSourceCheck(Base):
    """收費表／信用卡頁面的變動偵測：內容 hash 變了就標示需要人工重新核對。"""

    __tablename__ = "reference_source_checks"

    source_url: Mapped[str] = mapped_column(String(300), primary_key=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16))  # unchanged/changed/unreachable/first_seen
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
