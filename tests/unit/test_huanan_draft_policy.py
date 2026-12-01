from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase

from app.modules.huanan.draft_policy import (
    DraftRejected, RemittanceSnapshot, prepare_mock_draft, validate_mock_confirmation,
)


class MockDraftPolicyTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.snapshot = RemittanceSnapshot(
            obligation_id="demo-tuition", option_id="demo-wire", revision=2,
            currency="USD", amount=Decimal("1000"), new_cash_twd=Decimal("32650"),
            valid_until=self.now + timedelta(hours=1), recipient_name="Synthetic university",
            recipient_bank_code="DEMO", payment_reference="DEMO-TUITION",
            source_document_ids=("demo-document",), eligible=True,
        )
        self.context = {
            "linked": True, "expected_revision": 2,
            "available_twd": Decimal("32650"), "now": self.now,
        }

    def test_explicit_review_and_extra_review(self):
        draft = prepare_mock_draft(self.snapshot, **self.context, requires_extra_confirmation=True)
        for reviewed, extra in ((False, True), (True, False)):
            with self.subTest(reviewed=reviewed, extra_confirmed=extra):
                with self.assertRaisesRegex(DraftRejected, "^REVIEW_REQUIRED$"):
                    validate_mock_confirmation(draft, self.snapshot, **self.context,
                                               reviewed=reviewed, extra_confirmed=extra)
        validate_mock_confirmation(draft, self.snapshot, **self.context,
                                   reviewed=True, extra_confirmed=True)

    def test_rejects_ineligible_draft_inputs(self):
        cases = (
            ("HUANAN_NOT_LINKED", self.snapshot, {"linked": False}),
            ("STALE_REVISION", self.snapshot, {"expected_revision": 1}),
            ("QUOTE_EXPIRED", self.snapshot, {"now": self.snapshot.valid_until}),
            ("RECIPIENT_UNVERIFIED", replace(self.snapshot, source_document_ids=()), {}),
            ("RECIPIENT_UNVERIFIED", replace(self.snapshot, recipient_bank_code=" "), {}),
            ("OPTION_UNAVAILABLE", replace(self.snapshot, eligible=False), {}),
            ("INSUFFICIENT_FUNDS", self.snapshot, {"available_twd": Decimal("32649.99")}),
        )
        for code, snapshot, changed in cases:
            with self.subTest(code=code, changed=changed):
                with self.assertRaisesRegex(DraftRejected, f"^{code}$"):
                    prepare_mock_draft(snapshot, **(self.context | changed),
                                       requires_extra_confirmation=False)

    def test_confirmation_rechecks_funds_and_snapshot(self):
        draft = prepare_mock_draft(self.snapshot, **self.context, requires_extra_confirmation=False)
        cases = (
            ("INSUFFICIENT_FUNDS", self.snapshot, {"available_twd": Decimal("100")}),
            ("DRAFT_CHANGED", replace(self.snapshot, recipient_name="Another recipient"), {}),
            ("DRAFT_CHANGED", replace(self.snapshot, revision=3), {"expected_revision": 3}),
            ("QUOTE_EXPIRED", replace(self.snapshot, valid_until=self.now + timedelta(days=1)),
             {"now": self.snapshot.valid_until}),
        )
        for code, latest, changed in cases:
            with self.subTest(code=code, changed=changed):
                with self.assertRaisesRegex(DraftRejected, f"^{code}$"):
                    validate_mock_confirmation(draft, latest, **(self.context | changed),
                                               reviewed=True, extra_confirmed=False)
