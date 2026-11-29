from uuid import UUID

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    customer_status: Mapped[str] = mapped_column(String(24), default="guest")
    is_mock: Mapped[bool] = mapped_column(Boolean, default=True)
