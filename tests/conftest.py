"""Shared test setup: the suite always runs offline on sample data, even if .env has real keys,
and every test gets its own empty database (never your real travelmate.db).

To run the same tests against Postgres:  TEST_DATABASE_URL=postgresql://... python -m pytest -q
(every table in that database is emptied before each test, so use a throwaway database)."""
import os

import pytest

from travelmate import config


@pytest.fixture(autouse=True)
def offline_by_default(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "DUFFEL_STAYS_ENABLED", False)
    monkeypatch.setattr(config, "LITEAPI_KEY", "")
    test_url = os.getenv("TEST_DATABASE_URL", "").strip()
    if test_url:
        from travelmate import db
        monkeypatch.setattr(config, "DATABASE_URL", test_url)
        db.metadata.drop_all(db.engine())
        db.metadata.create_all(db.engine())
    else:
        monkeypatch.setattr(config, "DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
