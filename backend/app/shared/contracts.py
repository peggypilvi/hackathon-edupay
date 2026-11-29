from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, StringConstraints

T = TypeVar("T")
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class Envelope(BaseModel, Generic[T]):
    data: T
    revision: int


class DemoStatus(BaseModel):
    is_mock: Literal[True] = True


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: Currency
