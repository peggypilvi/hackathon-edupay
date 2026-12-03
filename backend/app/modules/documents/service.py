import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import engine
from app.modules.documents.models import (
    Deduction,
    Document,
    DocumentEvent,
    Extraction,
    Income,
    PaymentObligation,
    UserRevision,
)
from app.modules.documents.schemas import (
    ConfirmExtractionRequest,
    ImportDraft,
    ObligationDraft,
)


def money_text(amount: Decimal) -> str:
    rendered = format(amount, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def source_key(category: str, payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{category}:{canonical}".encode("utf-8")).hexdigest()


def merge_evidence(existing: list[dict], additions: list[dict]) -> list[dict]:
    merged = []
    seen = set()
    for evidence in [*existing, *additions]:
        marker = json.dumps(evidence, sort_keys=True, separators=(",", ":"))
        if marker not in seen:
            merged.append(evidence)
            seen.add(marker)
    return merged


def dump_draft(draft: ImportDraft) -> dict:
    return draft.model_dump(mode="json")


def store_extraction(
    session: Session,
    *,
    user_id: UUID,
    document_ids: list[UUID],
    draft: ImportDraft,
    validation_errors: list[str] | None = None,
) -> Extraction:
    data = dump_draft(draft)
    extraction = Extraction(
        id=uuid4(),
        user_id=user_id,
        document_ids=[str(document_id) for document_id in document_ids],
        proposed_obligations=data["proposed_obligations"],
        deductions=data["deductions"],
        incomes=data["incomes"],
        excluded=data["excluded"],
        evidence=data["evidence"],
        validation_errors=validation_errors or [],
        status="needs_correction" if validation_errors else "pending_review",
        revision=1,
    )
    session.add(extraction)
    for document_id in document_ids:
        document = session.get(Document, document_id)
        if document is not None and document.user_id == user_id:
            document.extraction_status = extraction.status
    session.commit()
    session.refresh(extraction)
    return extraction


def get_pending_document_events(
    user_id: UUID, session: Session | None = None
) -> list[dict]:
    if session is None:
        with Session(engine()) as owned_session:
            return get_pending_document_events(user_id, owned_session)
    rows = session.scalars(
        select(DocumentEvent)
        .where(
            DocumentEvent.user_id == user_id,
            DocumentEvent.status.in_(("pending", "failed")),
        )
        .order_by(DocumentEvent.created_at, DocumentEvent.event_id)
    ).all()
    return [
        {
            "event_id": str(row.event_id),
            "type": row.event_type,
            "revision": row.revision,
        }
        for row in rows
    ]


def mark_document_event_processed(
    user_id: UUID,
    event_id: UUID,
    *,
    succeeded: bool,
    session: Session | None = None,
) -> None:
    if session is None:
        with Session(engine()) as owned_session:
            mark_document_event_processed(
                user_id,
                event_id,
                succeeded=succeeded,
                session=owned_session,
            )
        return
    row = session.scalar(
        select(DocumentEvent).where(
            DocumentEvent.event_id == event_id, DocumentEvent.user_id == user_id
        )
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Document event not found."},
        )
    row.status = "processed" if succeeded else "failed"
    session.commit()


def extraction_response(extraction: Extraction) -> dict:
    return {
        "extraction_id": str(extraction.id),
        "document_ids": extraction.document_ids,
        "proposed_obligations": extraction.proposed_obligations,
        "deductions": extraction.deductions,
        "incomes": extraction.incomes,
        "excluded": extraction.excluded,
        "evidence": extraction.evidence,
        "validation_errors": extraction.validation_errors,
        "extraction_status": extraction.status,
    }


def _validate_document_ids(
    session: Session, user_id: UUID, document_ids: set[UUID]
) -> None:
    if not document_ids:
        return
    rows = session.scalars(
        select(Document.id).where(
            Document.user_id == user_id, Document.id.in_(document_ids)
        )
    ).all()
    if set(rows) != document_ids:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_SOURCE",
                "message": "A source document is not available to this user.",
            },
        )


def _obligation_source_payload(
    item: ObligationDraft, document_ids: list[UUID]
) -> dict:
    payload = {
        "name": item.name.strip().casefold(),
        "payee": item.payee.strip().casefold() if item.payee else None,
        "currency": item.currency,
        "reference_no": item.reference_no.strip().casefold()
        if item.reference_no
        else None,
    }
    if not item.reference_no and not document_ids:
        payload["due_date"] = item.due_date.isoformat()
    return payload


def _obligation_row(
    *,
    user_id: UUID,
    item: ObligationDraft,
    document_ids: list[UUID],
    source_key_value: str,
) -> PaymentObligation:
    return PaymentObligation(
        id=item.id,
        user_id=user_id,
        name=item.name,
        payee=item.payee,
        currency=item.currency,
        gross_amount=item.gross_amount,
        due_date=item.due_date,
        allowed_methods=item.allowed_methods,
        reference_no=item.reference_no,
        source_document_ids=[str(value) for value in document_ids],
        recurrence=item.recurrence,
        status="funding_pending",
        revision=1,
        recipient_details=item.recipient_details,
        source_evidence=[entry.model_dump(mode="json") for entry in item.evidence],
        source_key=source_key_value,
    )


def _serialize_confirmed(
    session: Session, extraction: Extraction, user_id: UUID
) -> dict:
    obligation_ids = [UUID(value) for value in extraction.confirmed_obligation_ids]
    deduction_ids = [UUID(value) for value in extraction.confirmed_deduction_ids]
    income_ids = [UUID(value) for value in extraction.confirmed_income_ids]
    obligations = session.scalars(
        select(PaymentObligation).where(
            PaymentObligation.user_id == user_id,
            PaymentObligation.id.in_(obligation_ids),
        )
    ).all() if obligation_ids else []
    deductions = session.scalars(
        select(Deduction).where(
            Deduction.user_id == user_id, Deduction.id.in_(deduction_ids)
        )
    ).all() if deduction_ids else []
    incomes = session.scalars(
        select(Income).where(
            Income.user_id == user_id, Income.id.in_(income_ids)
        )
    ).all() if income_ids else []
    return {
        "obligations": [
            {
                "id": str(row.id),
                "name": row.name,
                "payee": row.payee,
                "currency": row.currency,
                "gross_amount": money_text(row.gross_amount),
                "due_date": row.due_date.isoformat(),
                "source_document_ids": row.source_document_ids,
                "source_evidence": row.source_evidence,
                "status": row.status,
                "revision": row.revision,
            }
            for row in obligations
        ],
        "deductions": [
            {
                "id": str(row.id),
                "obligation_id": str(row.obligation_id),
                "amount": money_text(row.amount),
                "currency": row.currency,
                "condition": row.condition,
                "effective_status": row.effective_status,
                "source_evidence": row.source_evidence,
            }
            for row in deductions
        ],
        "incomes": [
            {
                "id": str(row.id),
                "name": row.name,
                "currency": row.currency,
                "amount": money_text(row.amount),
                "expected_date": row.expected_date.isoformat()
                if row.expected_date
                else None,
                "condition": row.condition,
                "status": row.status,
                "source_evidence": row.source_evidence,
            }
            for row in incomes
        ],
        "event_id": str(extraction.event_id) if extraction.event_id else None,
        "revision": extraction.event_revision or 0,
    }


def confirm_extraction(
    session: Session,
    *,
    user_id: UUID,
    extraction_id: UUID,
    request: ConfirmExtractionRequest,
) -> dict:
    extraction = session.scalar(
        select(Extraction).where(
            Extraction.id == extraction_id, Extraction.user_id == user_id
        )
    )
    if extraction is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Document import not found."},
        )
    if extraction.status == "confirmed":
        return _serialize_confirmed(session, extraction, user_id)
    if extraction.revision != request.expected_revision:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "STALE_REVISION",
                "message": "Refresh the document review before confirming.",
            },
        )

    document_ids = {UUID(value) for value in extraction.document_ids}
    for item in request.proposed_obligations:
        document_ids.update(item.source_document_ids)
        document_ids.update(
            evidence.document_id
            for evidence in item.evidence
            if evidence.document_id is not None
        )
    for item in request.deductions:
        if item.source_document_id:
            document_ids.add(item.source_document_id)
        document_ids.update(
            evidence.document_id
            for evidence in item.evidence
            if evidence.document_id is not None
        )
    for item in request.incomes:
        if item.source_document_id:
            document_ids.add(item.source_document_id)
        document_ids.update(
            evidence.document_id
            for evidence in item.evidence
            if evidence.document_id is not None
        )
    for item in request.excluded:
        if item.source_document_id:
            document_ids.add(item.source_document_id)
        document_ids.update(
            evidence.document_id
            for evidence in item.evidence
            if evidence.document_id is not None
        )
    document_ids.update(
        evidence.document_id
        for evidence in request.evidence
        if evidence.document_id is not None
    )
    _validate_document_ids(session, user_id, document_ids)

    obligation_map: dict[UUID, UUID] = {}
    confirmed_obligations: list[UUID] = []
    confirmed_deductions: list[UUID] = []
    confirmed_incomes: list[UUID] = []
    change_count = 0
    # Obligations created or already re-versioned in this confirmation; a deduction change on any
    # other existing obligation bumps that obligation's revision once (its net amount changed).
    versioned_obligations: set[UUID] = set()

    # Existing obligations are read with `FOR UPDATE` (the same row lock as `lock_obligation`), so
    # this confirmation waits for an H2 confirmation holding the lock, and an H2 confirmation
    # waits for this one; either way the later one sees committed amounts, deductions and
    # recipient details. Locks are held until the commit at the end. SQLite ignores them.

    for item in request.proposed_obligations:
        item_document_ids = item.source_document_ids or sorted(
            UUID(value) for value in extraction.document_ids
        )
        item_payload = _obligation_source_payload(item, item_document_ids)
        key = source_key("obligation", item_payload)
        row = session.scalar(
            select(PaymentObligation)
            .where(
                PaymentObligation.user_id == user_id,
                PaymentObligation.source_key == key,
            )
            .with_for_update()
        )
        if row is None:
            row = _obligation_row(
                user_id=user_id,
                item=item,
                document_ids=item_document_ids,
                source_key_value=key,
            )
            session.add(row)
            session.flush()
            versioned_obligations.add(row.id)
            change_count += 1
        else:
            source_document_ids = sorted(
                set(row.source_document_ids) | {str(value) for value in item_document_ids}
            )
            source_evidence = merge_evidence(
                row.source_evidence,
                [entry.model_dump(mode="json") for entry in item.evidence],
            )
            updated_values = {
                "name": item.name,
                "payee": item.payee,
                "gross_amount": item.gross_amount,
                "due_date": item.due_date,
                "allowed_methods": item.allowed_methods,
                "source_document_ids": source_document_ids,
                "recurrence": item.recurrence,
                "recipient_details": item.recipient_details,
                "source_evidence": source_evidence,
            }
            if any(getattr(row, field) != value for field, value in updated_values.items()):
                for field, value in updated_values.items():
                    setattr(row, field, value)
                row.revision += 1
                versioned_obligations.add(row.id)
                change_count += 1
        obligation_map[item.id] = row.id
        confirmed_obligations.append(row.id)

    for item in request.deductions:
        obligation_id = obligation_map.get(item.obligation_id, item.obligation_id)
        obligation = session.scalar(
            select(PaymentObligation)
            .where(
                PaymentObligation.id == obligation_id,
                PaymentObligation.user_id == user_id,
            )
            .with_for_update()
        )
        if obligation is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "INVALID_OBLIGATION",
                    "message": "A deduction must refer to an available obligation.",
                },
            )
        if item.currency != obligation.currency:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "CURRENCY_MISMATCH",
                    "message": "A deduction and its obligation must use the same currency.",
                },
            )
        evidence_identity = [
            {
                "page_number": entry.page_number,
                "quote": entry.quote,
                "field_path": entry.field_path,
            }
            for entry in item.evidence
            if entry.page_number is not None or entry.quote or entry.field_path
        ]
        condition_key = item.condition.strip().casefold() if item.condition else None
        payload = {
            "obligation_id": str(obligation_id),
            "currency": item.currency,
            "source_document_id": str(item.source_document_id)
            if item.source_document_id and not condition_key and not evidence_identity
            else None,
            "condition": condition_key,
            "evidence": evidence_identity,
        }
        if not payload["condition"] and not evidence_identity:
            payload["amount"] = money_text(item.amount)
        key = source_key("deduction", payload)
        row = session.scalar(
            select(Deduction).where(
                Deduction.user_id == user_id, Deduction.source_key == key
            )
        )
        deduction_changed = row is None
        if row is None:
            row = Deduction(
                id=item.id,
                user_id=user_id,
                obligation_id=obligation_id,
                amount=item.amount,
                currency=item.currency,
                condition=item.condition,
                effective_status=item.effective_status,
                source_document_id=item.source_document_id,
                source_evidence=[
                    entry.model_dump(mode="json") for entry in item.evidence
                ],
                source_key=key,
            )
            session.add(row)
            session.flush()
            change_count += 1
        elif (
            row.amount != item.amount
            or row.condition != item.condition
            or row.effective_status != item.effective_status
            or row.source_evidence != merge_evidence(
                row.source_evidence,
                [entry.model_dump(mode="json") for entry in item.evidence],
            )
        ):
            row.amount = item.amount
            row.condition = item.condition
            row.effective_status = item.effective_status
            row.source_evidence = merge_evidence(
                row.source_evidence,
                [entry.model_dump(mode="json") for entry in item.evidence],
            )
            if row.source_document_id is None:
                row.source_document_id = item.source_document_id
            deduction_changed = True
            change_count += 1
        if deduction_changed and obligation.id not in versioned_obligations:
            obligation.revision += 1
            versioned_obligations.add(obligation.id)
        confirmed_deductions.append(row.id)

    for item in request.incomes:
        evidence_payload = [entry.model_dump(mode="json") for entry in item.evidence]
        payload = {
            "name": item.name.strip().casefold(),
            "currency": item.currency,
            "expected_date": item.expected_date.isoformat()
            if item.expected_date
            else None,
            "condition": item.condition.strip().casefold() if item.condition else None,
            "evidence": [
                {
                    "page_number": entry.page_number,
                    "quote": entry.quote,
                    "field_path": entry.field_path,
                }
                for entry in item.evidence
                if entry.page_number is not None or entry.quote or entry.field_path
            ],
        }
        if item.expected_date is None and not item.condition and not payload["evidence"]:
            payload["source_document_id"] = (
                str(item.source_document_id) if item.source_document_id else None
            )
        key = source_key("income", payload)
        row = session.scalar(
            select(Income).where(
                Income.user_id == user_id, Income.source_key == key
            )
        )
        if row is None:
            row = Income(
                id=item.id,
                user_id=user_id,
                name=item.name,
                currency=item.currency,
                amount=item.amount,
                expected_date=item.expected_date,
                condition=item.condition,
                status=item.status,
                source_document_id=item.source_document_id,
                source_evidence=[
                    entry.model_dump(mode="json") for entry in item.evidence
                ],
                source_key=key,
            )
            session.add(row)
            session.flush()
            change_count += 1
        elif (
            row.amount != item.amount
            or row.condition != item.condition
            or row.status != item.status
            or row.source_evidence != merge_evidence(row.source_evidence, evidence_payload)
        ):
            row.amount = item.amount
            row.condition = item.condition
            row.status = item.status
            row.source_evidence = merge_evidence(row.source_evidence, evidence_payload)
            if row.source_document_id is None:
                row.source_document_id = item.source_document_id
            change_count += 1
        confirmed_incomes.append(row.id)

    revision = session.scalar(
        select(UserRevision)
        .where(UserRevision.user_id == user_id)
        .with_for_update()
    )
    if revision is None:
        revision = UserRevision(user_id=user_id, revision=0)
        session.add(revision)
        session.flush()

    if change_count:
        revision.revision += 1
        extraction.event_id = uuid4()
        extraction.event_revision = revision.revision
        session.add(
            DocumentEvent(
                event_id=extraction.event_id,
                user_id=user_id,
                revision=revision.revision,
                event_type="document_confirmed",
                status="pending",
            )
        )
    else:
        extraction.event_id = None
        extraction.event_revision = revision.revision

    extraction.status = "confirmed"
    extraction.revision += 1
    extraction.proposed_obligations = [
        item.model_dump(mode="json") for item in request.proposed_obligations
    ]
    extraction.deductions = [
        item.model_dump(mode="json") for item in request.deductions
    ]
    extraction.incomes = [item.model_dump(mode="json") for item in request.incomes]
    extraction.excluded = [item.model_dump(mode="json") for item in request.excluded]
    extraction.evidence = [item.model_dump(mode="json") for item in request.evidence]
    extraction.confirmed_obligation_ids = [str(value) for value in confirmed_obligations]
    extraction.confirmed_deduction_ids = [str(value) for value in confirmed_deductions]
    extraction.confirmed_income_ids = [str(value) for value in confirmed_incomes]
    extraction.confirmed_at = datetime.now(timezone.utc)
    for document_id in extraction.document_ids:
        document = session.get(Document, UUID(document_id))
        if document is not None and document.user_id == user_id:
            document.extraction_status = "confirmed"
    session.commit()
    return _serialize_confirmed(session, extraction, user_id)
