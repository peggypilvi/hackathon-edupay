from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase
from uuid import uuid4

from app.modules.huanan.confirmation import ConfirmationInputs, ConfirmationRequest, confirm_mock_draft
from app.modules.huanan.draft_policy import DraftRejected, MockDraft, RemittanceSnapshot


class MemoryDrafts:
    def __init__(self):
        self.drafts = {}
        self.confirmations = {}

    def find_by_key(self, key):
        return self.confirmations.get(key)

    def find_by_draft(self, draft_id):
        return next((item for item in self.confirmations.values()
                     if item.request.draft_id == draft_id), None)

    def has_confirmed_obligation(self, obligation_id):
        return any(item.snapshot.obligation_id == obligation_id for item in self.confirmations.values())

    def get_draft(self, draft_id):
        return self.drafts.get(draft_id)

    def save_confirmation(self, transaction):
        self.confirmations[transaction.request.idempotency_key] = transaction


class MemoryStore:
    def __init__(self):
        self.users = {}

    @contextmanager
    def locked_user(self, user_id):
        yield self.users.setdefault(user_id, MemoryDrafts())


class ConfirmationTests(TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.user = uuid4()
        self.now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.snapshot = RemittanceSnapshot(
            obligation_id="tuition", option_id="mock-wire", revision=2, currency="USD",
            amount=Decimal("1000"), new_cash_twd=Decimal("32650"),
            valid_until=self.now + timedelta(hours=1),
            recipient_name="Synthetic school", recipient_bank_code="DEMO",
            payment_reference="TUITION", source_document_ids=("demo-document",), eligible=True,
        )
        self.request = ConfirmationRequest(uuid4(), "demo-key", 2, True, True)
        with self.store.locked_user(self.user) as drafts:
            drafts.drafts[self.request.draft_id] = MockDraft(self.snapshot, True)
        self.available = Decimal("32650")
        self.load_count = 0

    def load_inputs(self, drafts, snapshot):
        self.load_count += 1
        return ConfirmationInputs(self.snapshot, True, self.available)

    def confirm(self, request=None, user=None):
        return confirm_mock_draft(
            self.store, user or self.user, request or self.request,
            load_inputs=self.load_inputs, clock=lambda: self.now,
        )

    def test_identical_retry_returns_original_even_after_quote_expires(self):
        first = self.confirm()
        self.assertEqual(first.status, "confirmed_mock")
        self.assertTrue(first.is_mock)
        self.now += timedelta(hours=2)
        self.assertEqual(self.confirm(), first)
        self.assertEqual(self.load_count, 1)

    def test_conflicting_request_and_double_confirmation_rejected(self):
        self.confirm()
        for change, code in (
            ({"reviewed": False}, "IDEMPOTENCY_CONFLICT"),
            ({"draft_id": uuid4()}, "IDEMPOTENCY_CONFLICT"),
            ({"idempotency_key": "another-key"}, "DRAFT_ALREADY_CONFIRMED"),
        ):
            with self.subTest(code=code):
                with self.assertRaisesRegex(DraftRejected, f"^{code}$"):
                    self.confirm(replace(self.request, **change))

    def test_failed_validation_does_not_consume_key(self):
        self.available = Decimal("100")
        with self.assertRaisesRegex(DraftRejected, "^INSUFFICIENT_FUNDS$"):
            self.confirm()
        self.available = Decimal("32650")
        self.assertTrue(self.confirm().is_mock)

    def test_other_browser_cannot_confirm_draft(self):
        with self.assertRaisesRegex(DraftRejected, "^DRAFT_NOT_FOUND$"):
            self.confirm(user=uuid4())
        self.assertEqual(self.load_count, 0)
