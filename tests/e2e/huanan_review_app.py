"""Temporary ASGI entry point for the H2 browser review environment."""

import json
import os
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
from uuid import uuid4

if os.getenv("EDUPAY_H2_REVIEW") != "true" or os.getenv("BEDROCK_MODE") != "mock":
    raise RuntimeError("The H2 review app requires an isolated Mock environment.")

from app.core.config import FIXTURE_PATH
from app.main import app
from app.modules.documents.schemas import ImportDraft
from app.modules.huanan import draft_router, draft_service, quotes


class ReviewClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 2, tzinfo=tz)


quotes.datetime = ReviewClock
clock = partial(ReviewClock.now, timezone.utc)
draft_router.create_huanan_draft = partial(draft_service.create_huanan_draft, clock=clock)
draft_router.confirm_huanan_draft = partial(draft_service.confirm_huanan_draft, clock=clock)
app.include_router(draft_router.router, prefix="/api/v1")

DOCUMENT_FIXTURES = FIXTURE_PATH.parent / "documents"


class ReviewDocumentExtractor:
    def __init__(self):
        manifest = json.loads((DOCUMENT_FIXTURES / "manifest.json").read_text())
        self.samples = {
            (item["sha256"], item["size_bytes"]): item["expected"]
            for item in manifest["documents"]
            if manifest["synthetic"] is True and (
                item["set"] in {"b_student_exchange", "a_demo"}
                or item["path"] == "synthetic/07_wire_instructions.pdf"
            )
        }

    async def extract(self, *, content: bytes, mime_type: str) -> ImportDraft:
        expected = self.samples.get((sha256(content).hexdigest(), len(content)))
        if mime_type != "application/pdf" or expected is None:
            return ImportDraft()
        draft = ImportDraft.model_validate_json((DOCUMENT_FIXTURES / expected).read_text())
        # Fixture IDs are shared; each upload needs fresh IDs for A's confirmation flow.
        obligation_ids = {item.id: uuid4() for item in draft.proposed_obligations}
        for item in draft.proposed_obligations:
            item.id = obligation_ids[item.id]
        for item in draft.deductions:
            item.id = uuid4()
            item.obligation_id = obligation_ids.get(item.obligation_id, item.obligation_id)
        for item in draft.incomes:
            item.id = uuid4()
        return draft


app.state.document_extractor = ReviewDocumentExtractor()


@app.get("/api/v1/h2-review")
def review_marker():
    return {"isolated_h2_review": True}
