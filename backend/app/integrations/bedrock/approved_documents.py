"""Server-side provenance for the team's approved synthetic PDF sample set."""

import json
from functools import lru_cache
from hashlib import sha256

from app.core.config import FIXTURE_PATH


@lru_cache(maxsize=1)
def _approved_pdfs() -> frozenset[tuple[int, str]]:
    try:
        manifest = json.loads((FIXTURE_PATH.parent / "documents" / "manifest.json").read_text())
    except (OSError, ValueError):
        return frozenset()
    if not isinstance(manifest, dict) or manifest.get("synthetic") is not True:
        return frozenset()
    return frozenset(
        (item["size_bytes"], item["sha256"])
        for item in manifest.get("documents", [])
        if item.get("set") in {"b_student_exchange", "a_demo"} and item.get("mime_type") == "application/pdf"
    )


def is_approved_demo_pdf(content: bytes, mime_type: str) -> bool:
    return mime_type == "application/pdf" and isinstance(content, bytes) and (
        len(content), sha256(content).hexdigest(),
    ) in _approved_pdfs()
