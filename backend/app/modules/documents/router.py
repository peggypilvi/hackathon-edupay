import hashlib
import json
import os
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.integrations.bedrock.approved_documents import is_approved_demo_pdf
from app.modules.documents.auth import require_user_id
from app.modules.documents.extractor import (
    DocumentExtractionOutputError,
    DocumentExtractionProviderError,
    configured_document_extractor,
)
from app.modules.documents.models import Document
from app.modules.documents.schemas import (
    ConfirmExtractionRequest,
    ImportDraft,
    SourceEvidence,
)
from app.modules.documents.service import (
    confirm_extraction,
    extraction_response,
    store_extraction,
)
from app.modules.payments.planning import replan_after_document_confirmed
from app.modules.payments.service import current_user_revision
from app.shared.contracts import Envelope

router = APIRouter(prefix="/api/v1", tags=["documents"])

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_TOTAL_BYTES = 30 * 1024 * 1024
MAX_FILE_COUNT = 10
SUPPORTED_MIME_TYPES = {
    "application/pdf": lambda content: content.startswith(b"%PDF-"),
    "image/jpeg": lambda content: content.startswith(b"\xff\xd8\xff"),
    "image/png": lambda content: content.startswith(b"\x89PNG\r\n\x1a\n"),
}


def _detect_mime_type(content: bytes) -> str | None:
    for mime_type, signature_check in SUPPORTED_MIME_TYPES.items():
        if signature_check(content):
            return mime_type
    return None


def _validation_messages(error: ValidationError) -> list[str]:
    return [
        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
        for item in error.errors()
    ]


def _draft_with_sources(draft: ImportDraft, document_ids: list[UUID]) -> ImportDraft:
    fallback_evidence = [SourceEvidence(document_id=value) for value in document_ids]

    def evidence_with_source(evidence: list[SourceEvidence]) -> list[SourceEvidence]:
        if not document_ids:
            return evidence
        if not evidence:
            return fallback_evidence
        return [
            item.model_copy(
                update={
                    "document_id": item.document_id or document_ids[0],
                }
            )
            for item in evidence
        ]

    obligations = []
    for item in draft.proposed_obligations:
        updates = {}
        if document_ids:
            updates = {
                "source_document_ids": item.source_document_ids or document_ids,
                "evidence": evidence_with_source(item.evidence),
            }
        obligations.append(item.model_copy(update=updates))

    deductions = []
    for item in draft.deductions:
        updates = {"effective_status": "pending_review"}
        if document_ids:
            updates.update(
                {
                    "source_document_id": item.source_document_id or document_ids[0],
                    "evidence": evidence_with_source(item.evidence),
                }
            )
        deductions.append(item.model_copy(update=updates))

    incomes = []
    for item in draft.incomes:
        updates = {"status": "pending_review"}
        if document_ids:
            updates.update(
                {
                    "source_document_id": item.source_document_id or document_ids[0],
                    "evidence": evidence_with_source(item.evidence),
                }
            )
        incomes.append(item.model_copy(update=updates))

    excluded = []
    for item in draft.excluded:
        updates = {}
        if document_ids:
            updates = {
                "source_document_id": item.source_document_id or document_ids[0],
                "evidence": evidence_with_source(item.evidence),
            }
        excluded.append(item.model_copy(update=updates))

    return draft.model_copy(
        update={
            "proposed_obligations": obligations,
            "deductions": deductions,
            "incomes": incomes,
            "excluded": excluded,
            "evidence": evidence_with_source(draft.evidence),
        }
    )


@router.get("/documents")
def list_documents(
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[list[dict]]:
    """File names of the user's uploads, so pages can label document sources. File contents are
    never stored, so there is nothing else to return."""
    rows = session.scalars(
        select(Document).where(Document.user_id == user_id).order_by(Document.created_at, Document.id)
    ).all()
    return Envelope(
        data=[{"id": str(row.id), "filename": row.filename} for row in rows],
        revision=current_user_revision(session, user_id),
    )


@router.post("/documents/import")
async def import_documents(
    request: Request,
    files: list[UploadFile] | None = File(default=None),
    manual: str | None = Form(default=None),
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    uploads = files or []
    if len(uploads) > MAX_FILE_COUNT:
        raise HTTPException(
            status_code=413,
            detail={
                "code": "TOO_MANY_FILES",
                "message": f"Upload no more than {MAX_FILE_COUNT} files at once.",
            },
        )
    if not uploads and not manual:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "EMPTY_IMPORT",
                "message": "Select at least one PDF/image or enter a manual draft.",
            },
        )

    upload_contents: list[tuple[UploadFile, bytes, str]] = []
    total_bytes = 0
    for upload in uploads:
        content = await upload.read(MAX_FILE_BYTES + 1)
        if not content:
            raise HTTPException(
                status_code=422,
                detail={"code": "EMPTY_FILE", "message": "Uploaded files cannot be empty."},
            )
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "FILE_TOO_LARGE",
                    "message": "Each uploaded file must be 15 MiB or smaller.",
                },
            )
        total_bytes += len(content)
        if total_bytes > MAX_TOTAL_BYTES:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "UPLOAD_TOO_LARGE",
                    "message": "The combined upload must be 30 MiB or smaller.",
                },
            )
        mime_type = _detect_mime_type(content)
        if mime_type is None or (
            upload.content_type
            and upload.content_type not in (mime_type, "application/octet-stream")
        ):
            raise HTTPException(
                status_code=415,
                detail={
                    "code": "UNSUPPORTED_MEDIA_TYPE",
                    "message": "Only valid PDF, JPEG, and PNG files are supported.",
                },
            )
        upload_contents.append((upload, content, mime_type))
    document_ids = []
    upload_document_ids = []
    # Shown on the review page to group items by file. The name of this upload, not the stored one,
    # so a re-uploaded file is labelled the way the user just picked it.
    document_names: dict[UUID, str] = {}
    for upload, content, mime_type in upload_contents:
        content_hash = hashlib.sha256(content).hexdigest()
        filename = ((upload.filename or "uploaded-document").replace("\\", "/").split("/")[-1])[:255]
        document = session.scalar(
            select(Document).where(
                Document.user_id == user_id, Document.content_hash == content_hash
            )
        )
        if document is None:
            document = Document(
                id=uuid4(),
                user_id=user_id,
                filename=filename,
                mime_type=mime_type,
                storage_ref=f"sha256:{content_hash}",
                content_hash=content_hash,
                extraction_status="pending_review",
            )
            session.add(document)
            session.flush()
        upload_document_ids.append(document.id)
        if document.id not in document_ids:
            document_ids.append(document.id)
            document_names[document.id] = filename

    validation_errors: list[str] = []
    manual_draft: ImportDraft | None = None
    if manual:
        try:
            manual_payload = json.loads(manual)
            if not isinstance(manual_payload, dict):
                raise ValueError("Manual draft must be a JSON object.")
            manual_draft = ImportDraft.model_validate(manual_payload)
        except (json.JSONDecodeError, ValueError) as error:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "INVALID_MANUAL_DRAFT",
                    "message": "Manual draft must contain valid JSON.",
                },
            ) from error
        except ValidationError as error:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "INVALID_MANUAL_DRAFT",
                    "message": "; ".join(_validation_messages(error)),
                },
            ) from error

    aws_mode = os.getenv("BEDROCK_MODE", "mock").strip().lower() == "aws"
    if manual_draft is not None and (
        manual_draft.proposed_obligations
        or manual_draft.deductions
        or manual_draft.incomes
        or manual_draft.excluded
    ):
        draft = manual_draft
    elif upload_contents and aws_mode and (
        os.getenv("BEDROCK_APPROVED_PDF_DEMO") != "true"
        or not all(is_approved_demo_pdf(content, mime_type) for _, content, mime_type in upload_contents)
    ):
        draft = ImportDraft()
        validation_errors.append("此批含未核准的示範檔案，未送 AWS。請手動輸入或只上傳專案附的合成 PDF。")
    elif upload_contents:
        extractor = getattr(request.app.state, "document_extractor", None)
        if extractor is None:
            try:
                extractor = configured_document_extractor()
            except DocumentExtractionProviderError as error:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "code": "DOCUMENT_EXTRACTION_UNAVAILABLE",
                        "message": "Document extraction is temporarily unavailable.",
                    },
                ) from error
        if extractor is None:
            draft = ImportDraft()
            validation_errors.append(
                "No document extraction provider is configured; review and enter fields manually."
            )
        else:
            extracted_drafts = []
            for index, (_, content, mime_type) in enumerate(upload_contents):
                try:
                    extracted = ImportDraft.model_validate(
                        await extractor.extract(content=content, mime_type=mime_type)
                    )
                    extracted_drafts.append(
                        _draft_with_sources(extracted, [upload_document_ids[index]])
                    )
                except DocumentExtractionOutputError:
                    validation_errors.append(
                        "The extraction provider returned invalid output; review and enter fields manually."
                    )
                except ValidationError as error:
                    validation_errors.extend(_validation_messages(error))
                except DocumentExtractionProviderError as error:
                    if aws_mode:
                        validation_errors.append("AWS 示範辨識暫時無法使用，請先手動輸入資料。")
                        break
                    raise HTTPException(
                        status_code=503,
                        detail={
                            "code": "DOCUMENT_EXTRACTION_UNAVAILABLE",
                            "message": "Document extraction is temporarily unavailable.",
                        },
                    ) from error
            if validation_errors:
                draft = ImportDraft()
            else:
                draft = ImportDraft(
                    proposed_obligations=[
                        item
                        for result in extracted_drafts
                        for item in result.proposed_obligations
                    ],
                    deductions=[
                        item for result in extracted_drafts for item in result.deductions
                    ],
                    incomes=[item for result in extracted_drafts for item in result.incomes],
                    excluded=[item for result in extracted_drafts for item in result.excluded],
                    evidence=[item for result in extracted_drafts for item in result.evidence],
                )
    else:
        draft = manual_draft if manual_draft is not None else ImportDraft()

    if (
        not draft.proposed_obligations
        and not draft.deductions
        and not draft.incomes
        and not draft.excluded
        and not validation_errors
    ):
        validation_errors.append("No structured items were extracted; enter data manually.")

    draft = _draft_with_sources(draft, document_ids)
    extraction = store_extraction(
        session,
        user_id=user_id,
        document_ids=document_ids,
        draft=draft,
        validation_errors=validation_errors,
    )
    documents = [{"id": str(value), "filename": document_names[value]} for value in document_ids]
    return Envelope(data={**extraction_response(extraction), "documents": documents},
                    revision=extraction.revision)


@router.post("/documents/{extraction_id}/confirm")
def confirm_document_import(
    extraction_id: str,
    payload: ConfirmExtractionRequest,
    user_id: UUID = Depends(require_user_id),
    session: Session = Depends(database_session),
) -> Envelope[dict]:
    try:
        parsed_id = UUID(extraction_id)
    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Document import not found."},
        ) from error
    result = confirm_extraction(
        session,
        user_id=user_id,
        extraction_id=parsed_id,
        request=payload,
    )
    # Committed above; ask C to re-plan now instead of waiting for the FX page (a failure is only reported).
    plan_update = replan_after_document_confirmed(session, user_id, result["event_id"])
    return Envelope(data={**result, "plan_update": plan_update}, revision=result["revision"])
