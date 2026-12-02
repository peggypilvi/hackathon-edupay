"""Opt-in tests against an isolated PostgreSQL instance."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.modules.huanan.confirmation import ConfirmationInputs, ConfirmationRequest, confirm_mock_draft
from app.modules.huanan.draft_policy import DraftRejected, MockDraft, RemittanceSnapshot
from app.modules.huanan.draft_store import PostgresDraftStore, PostgresUserDrafts, confirmation_rows, metadata


@pytest.fixture
def workspace():
    url = os.getenv("EDUPAY_H2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set EDUPAY_H2_TEST_DATABASE_URL to an isolated PostgreSQL instance.")
    engine = create_engine(url)
    if engine.dialect.name != "postgresql":
        engine.dispose()
        pytest.fail("H2 concurrency tests require PostgreSQL.")
    schema = "h2_test_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    try:
        metadata.create_all(isolated)
        sessions = sessionmaker(isolated)
        store = PostgresDraftStore(sessions)
        user = uuid4()
        clock = datetime.now(timezone.utc)
        snapshot = RemittanceSnapshot(
            "tuition", "mock-wire", 2, "USD", Decimal("1000.25"), Decimal("32650"),
            clock + timedelta(hours=1), "Synthetic school", "DEMO", "TUITION",
            ("demo-document",), True,
        )
        with store.locked_user(user) as drafts:
            draft_id = drafts.add_draft(MockDraft(snapshot, True))
        request = ConfirmationRequest(draft_id, "mock-key", 2, True, True)
        yield store, sessions, user, clock, snapshot, request
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def test_concurrent_same_key_returns_original_and_keeps_one_row(workspace):
    store, sessions, user, clock, snapshot, request = workspace
    simultaneous = Barrier(2, timeout=5)
    loads = []

    def load(drafts, previously_saved):
        assert previously_saved == snapshot
        loads.append(previously_saved)
        return ConfirmationInputs(snapshot, True, Decimal("50000"))

    def submit():
        simultaneous.wait()
        return confirm_mock_draft(store, user, request, load_inputs=load, clock=lambda: clock)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = (pool.submit(submit) for _ in range(2))
        assert first.result(timeout=10) == replay.result(timeout=10)
    assert loads == [snapshot]
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(confirmation_rows)) == 1
    with pytest.raises(DraftRejected, match="^IDEMPOTENCY_CONFLICT$"):
        confirm_mock_draft(store, user, replace(request, reviewed=False),
                           load_inputs=load, clock=lambda: clock)
    with pytest.raises(DraftRejected, match="^DRAFT_ALREADY_CONFIRMED$"):
        confirm_mock_draft(store, user, replace(request, idempotency_key="new-key"),
                           load_inputs=load, clock=lambda: clock)
    with pytest.raises(DraftRejected, match="^DRAFT_NOT_FOUND$"):
        confirm_mock_draft(store, uuid4(), request, load_inputs=load, clock=lambda: clock)


def test_write_failure_rolls_back_confirmation_and_allows_retry(workspace, monkeypatch):
    store, sessions, user, clock, snapshot, request = workspace
    save = PostgresUserDrafts.save_confirmation

    def save_then_fail(drafts, transaction):
        save(drafts, transaction)
        raise RuntimeError("simulated failure after insert")

    def load(drafts, previously_saved):
        return ConfirmationInputs(snapshot, True, Decimal("50000"))

    with monkeypatch.context() as patches:
        patches.setattr(PostgresUserDrafts, "save_confirmation", save_then_fail)
        with pytest.raises(RuntimeError, match="simulated failure"):
            confirm_mock_draft(store, user, request, load_inputs=load, clock=lambda: clock)

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(confirmation_rows)) == 0
    assert confirm_mock_draft(store, user, request, load_inputs=load, clock=lambda: clock).is_mock
