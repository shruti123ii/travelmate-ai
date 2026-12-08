"""Shared test setup: the suite always runs offline on sample data, even if .env has real keys,
and every test gets its own empty database (never your real travelmate.db)."""
import pytest

from travelmate import config


@pytest.fixture(autouse=True)
def offline_by_default(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "DUFFEL_STAYS_ENABLED", False)
    monkeypatch.setattr(config, "LITEAPI_KEY", "")
    monkeypatch.setattr(config, "DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
