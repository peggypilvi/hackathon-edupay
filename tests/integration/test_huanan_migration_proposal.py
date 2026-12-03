"""Run the unregistered H2 migration against an isolated PostgreSQL schema."""

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app.modules.huanan.confirmation import ConfirmationInputs, ConfirmationRequest, confirm_mock_draft
from app.modules.huanan.draft_policy import MockDraft, RemittanceSnapshot
from app.modules.huanan.draft_store import PostgresDraftStore
from app.shared.models import User


def test_h2_migration_review_upgrade_and_downgrade(tmp_path):
    url = os.getenv("EDUPAY_H2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set EDUPAY_H2_TEST_DATABASE_URL to an isolated PostgreSQL instance.")
    backend = Path(__file__).resolve().parents[2] / "backend"
    shared_versions = backend / "migrations/versions"
    proposal_versions = backend / "app/modules/huanan/migration_proposals"
    config = tmp_path / "h2-alembic.ini"
    config.write_text(
        "[alembic]\n"
        f"script_location = {backend / 'migrations'}\n"
        f"prepend_sys_path = {backend}\n"
        "version_path_separator = os\n"
        f"version_locations = {shared_versions}{os.pathsep}{proposal_versions}\n",
        encoding="utf-8",
    )
    schema = "h2_migration_test_" + uuid4().hex
    admin = create_engine(url)
    if admin.dialect.name != "postgresql":
        admin.dispose()
        pytest.fail("H2 migration tests require PostgreSQL.")
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))
    target_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    target = create_engine(target_url)
    sessions = sessionmaker(target)
    env = os.environ | {"DATABASE_URL": target_url.render_as_string(hide_password=False)}

    def migrate(*args, candidate=True):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c",
             str(config if candidate else backend / "alembic.ini"), *args],
            cwd=backend, env=env, capture_output=True, check=True, text=True, timeout=25,
        )
        return result.stdout

    try:
        assert "0008_card_fx_details (head)" in migrate("heads", candidate=False)
        assert "0009_huanan_mock_drafts" not in migrate("heads", candidate=False)
        migrate("upgrade", "0008_card_fx_details", candidate=False)
        existing_tables = set(inspect(target).get_table_names())
        with sessions.begin() as session:
            user_id = uuid4()
            session.add(User(id=user_id, is_mock=True, customer_status="huanan_linked"))

        migrate("upgrade", "head")
        assert "0009_huanan_mock_drafts (head)" in migrate("current")
        tables = inspect(target)
        assert set(tables.get_table_names()) - existing_tables == {
            "huanan_mock_drafts", "huanan_mock_confirmations",
        }
        assert {"user_id", "draft_id"} == set(tables.get_pk_constraint(
            "huanan_mock_confirmations",
        )["constrained_columns"])
        unique_columns = {tuple(item["column_names"])
                          for item in tables.get_unique_constraints("huanan_mock_confirmations")}
        assert {("user_id", "idempotency_key"), ("user_id", "obligation_id")} <= unique_columns

        now = datetime.now(timezone.utc)
        snapshot = RemittanceSnapshot(
            "synthetic-tuition", "mock-wire", 2, "USD", Decimal("1000.25"), Decimal("32650"),
            now + timedelta(hours=1), "Synthetic School", "DEMO", "TUITION", ("demo-document",), True,
        )
        store = PostgresDraftStore(sessions)
        with store.locked_user(user_id) as drafts:
            draft_id = drafts.add_draft(MockDraft(snapshot, True))
        request = ConfirmationRequest(draft_id, "demo-key", 2, True, True)
        confirmed = confirm_mock_draft(
            store, user_id, request, clock=lambda: now,
            load_inputs=lambda drafts, saved: ConfirmationInputs(saved, True, Decimal("50000")),
        )
        assert confirmed.snapshot == snapshot

        migrate("downgrade", "0008_card_fx_details")
        assert "0008_card_fx_details" in migrate("current", candidate=False)
        assert set(inspect(target).get_table_names()) == existing_tables
        with sessions() as session:
            assert session.get(User, user_id).customer_status == "huanan_linked"
    finally:
        target.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()
