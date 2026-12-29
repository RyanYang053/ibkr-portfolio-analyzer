import os
from datetime import date
from uuid import uuid4

import pytest

from app.db.scheduler_store import complete_job, try_acquire_job


@pytest.mark.skipif(not os.getenv("DATABASE_URL", "").startswith("postgresql"), reason="needs DATABASE_URL of a Postgres database")
def test_postgres_scheduler_concurrent_claim_only_one_worker_wins(monkeypatch):
    monkeypatch.setattr("app.core.config.settings.persistence_backend", "postgres")
    # A new account each time, so the test can run again on the same database.
    account = f"U{uuid4().hex[:8]}"
    business_date = date(2026, 7, 11)
    first = try_acquire_job("scheduled_analysis", account, business_date, "morning")
    second = try_acquire_job("scheduled_analysis", account, business_date, "morning")
    assert first is True
    assert second is False
    complete_job("scheduled_analysis", account, business_date, "morning", status="completed")
    third = try_acquire_job("scheduled_analysis", account, business_date, "morning")
    assert third is False
