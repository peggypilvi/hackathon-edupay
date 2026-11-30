from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from typing_extensions import Annotated

Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceEvidence(StrictModel):
    document_id: UUID | None = None
    page_number: int | None = Field(default=None, ge=1)
    quote: str | None = Field(default=None, max_length=1000)
    field_path: str | None = Field(default=None, max_length=120)


class ObligationDraft(StrictModel):
    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1, max_length=200)
    payee: str | None = Field(default=None, max_length=200)
    currency: Currency
    gross_amount: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    due_date: date
    allowed_methods: list[str] = Field(default_factory=lambda: ["wire"], min_length=1)
    reference_no: str | None = Field(default=None, max_length=120)
    recurrence: str | None = Field(default=None, max_length=80)
    recipient_details: dict[str, str] = Field(default_factory=dict)
    source_document_ids: list[UUID] = Field(default_factory=list)
    evidence: list[SourceEvidence] = Field(default_factory=list)

    @field_validator("gross_amount", mode="before")
    @classmethod
    def amount_must_be_a_string(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("Amount must be a decimal string.")
        return value


class DeductionDraft(StrictModel):
    id: UUID = Field(default_factory=uuid4)
    obligation_id: UUID
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    currency: Currency
    condition: str | None = Field(default=None, max_length=500)
    effective_status: Literal["pending_review", "confirmed"] = "pending_review"
    source_document_id: UUID | None = None
    evidence: list[SourceEvidence] = Field(default_factory=list)

    @field_validator("amount", mode="before")
    @classmethod
    def amount_must_be_a_string(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("Amount must be a decimal string.")
        return value


class IncomeDraft(StrictModel):
    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1, max_length=200)
    currency: Currency
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    expected_date: date | None = None
    condition: str | None = Field(default=None, max_length=500)
    status: Literal["pending_review", "confirmed"] = "pending_review"
    source_document_id: UUID | None = None
    evidence: list[SourceEvidence] = Field(default_factory=list)

    @field_validator("amount", mode="before")
    @classmethod
    def amount_must_be_a_string(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("Amount must be a decimal string.")
        return value


class ExcludedItem(StrictModel):
    item_type: Literal["obligation", "deduction", "income"] | None = None
    source_document_id: UUID | None = None
    reason: str = Field(min_length=1, max_length=500)
    candidate_data: dict[str, str] = Field(default_factory=dict)
    evidence: list[SourceEvidence] = Field(default_factory=list)


class ImportDraft(StrictModel):
    proposed_obligations: list[ObligationDraft] = Field(default_factory=list)
    deductions: list[DeductionDraft] = Field(default_factory=list)
    incomes: list[IncomeDraft] = Field(default_factory=list)
    excluded: list[ExcludedItem] = Field(default_factory=list)
    evidence: list[SourceEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def item_ids_must_be_unique(self) -> "ImportDraft":
        id_lists = (
            [item.id for item in self.proposed_obligations],
            [item.id for item in self.deductions],
            [item.id for item in self.incomes],
        )
        if any(len(values) != len(set(values)) for values in id_lists):
            raise ValueError("Items of the same type must have unique IDs.")
        return self


class ConfirmExtractionRequest(ImportDraft):
    expected_revision: int = Field(ge=1)


class UpdateObligationStatusRequest(StrictModel):
    status: Literal[
        "funding_pending",
        "funding_partial",
        "ready",
        "sent",
        "received",
    ]
    expected_revision: int = Field(ge=1)
