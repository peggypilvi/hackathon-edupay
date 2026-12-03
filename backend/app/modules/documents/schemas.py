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

# Payment method codes B's payment comparison understands (optimizer/costs.py). Free text such as
# "international wire transfer" would make every option look ineligible, so only these are stored.
PAYMENT_METHODS = ("wire", "card", "third_party", "ach")
PaymentMethod = Literal["wire", "card", "third_party", "ach"]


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
    allowed_methods: list[PaymentMethod] = Field(default_factory=lambda: ["wire"], min_length=1)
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


# Keys the H2 remittance draft reads (huanan/draft_inputs.py). Edits accept only these.
RECIPIENT_DETAIL_KEYS = ("recipient_name", "recipient_bank_code", "account_number")


class UpdateObligationRequest(StrictModel):
    """Partial edit of a confirmed obligation. Omitted fields stay unchanged.

    `currency` is deliberately not editable (extra fields are rejected): changing it would
    invalidate deductions, FX plans and payment options. Delete and recreate instead.
    """

    expected_revision: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    payee: str | None = Field(default=None, max_length=200)
    gross_amount: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=6)
    due_date: date | None = None
    allowed_methods: list[PaymentMethod] | None = Field(default=None, min_length=1)
    reference_no: str | None = Field(default=None, max_length=120)
    recipient_details: dict[str, Annotated[str, StringConstraints(max_length=200)]] | None = None

    @field_validator("gross_amount", mode="before")
    @classmethod
    def amount_must_be_a_string(cls, value: object) -> object:
        if value is not None and not isinstance(value, str):
            raise ValueError("Amount must be a decimal string.")
        return value

    @field_validator("recipient_details")
    @classmethod
    def only_known_recipient_keys(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        unknown = set(value) - set(RECIPIENT_DETAIL_KEYS)
        if unknown:
            raise ValueError("Unknown recipient detail keys.")
        return {key: text.strip() for key, text in value.items() if text.strip()}

    @model_validator(mode="after")
    def at_least_one_field(self) -> "UpdateObligationRequest":
        if not self.model_fields_set - {"expected_revision"}:
            raise ValueError("Provide at least one field to change.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Name cannot be empty.")
        for field in ("gross_amount", "due_date", "allowed_methods"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


def _require_fields(model: BaseModel, not_null: tuple[str, ...]) -> None:
    if not model.model_fields_set - {"expected_revision"}:
        raise ValueError("Provide at least one field to change.")
    for field in not_null:
        if field in model.model_fields_set and getattr(model, field) is None:
            raise ValueError(f"{field} cannot be null.")


class UpdateDeductionRequest(StrictModel):
    """Partial edit of one deduction. `expected_revision` is its obligation's revision.

    Currency and the linked obligation are not editable: delete the deduction and add it again
    from the document instead.
    """

    expected_revision: int = Field(ge=1)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=6)
    condition: str | None = Field(default=None, max_length=500)
    effective_status: Literal["pending_review", "confirmed"] | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def amount_must_be_a_string(cls, value: object) -> object:
        if value is not None and not isinstance(value, str):
            raise ValueError("Amount must be a decimal string.")
        return value

    @field_validator("condition")
    @classmethod
    def blank_condition_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def at_least_one_field(self) -> "UpdateDeductionRequest":
        _require_fields(self, ("amount", "effective_status"))
        return self


class UpdateIncomeRequest(StrictModel):
    """Partial edit of one income. `expected_revision` is the user revision from `GET /incomes`.

    Currency is not editable, as for obligations.
    """

    expected_revision: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=6)
    expected_date: date | None = None
    condition: str | None = Field(default=None, max_length=500)
    status: Literal["pending_review", "confirmed"] | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def amount_must_be_a_string(cls, value: object) -> object:
        if value is not None and not isinstance(value, str):
            raise ValueError("Amount must be a decimal string.")
        return value

    @field_validator("condition")
    @classmethod
    def blank_condition_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def at_least_one_field(self) -> "UpdateIncomeRequest":
        _require_fields(self, ("name", "amount", "status"))
        return self


class UpdateObligationStatusRequest(StrictModel):
    status: Literal[
        "funding_pending",
        "funding_partial",
        "ready",
        "sent",
        "received",
    ]
    expected_revision: int = Field(ge=1)
