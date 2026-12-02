"""Temporary ASGI entry point for the H2 browser review environment."""

import os
from datetime import datetime, timezone
from functools import partial

if os.getenv("EDUPAY_H2_REVIEW") != "true" or os.getenv("BEDROCK_MODE") != "mock":
    raise RuntimeError("The H2 review app requires an isolated Mock environment.")

from app.main import app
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


@app.get("/api/v1/h2-review")
def review_marker():
    return {"isolated_h2_review": True}
