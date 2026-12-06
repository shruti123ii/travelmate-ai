"""Shared test setup: the suite always runs offline on sample data, even if .env has real keys."""
import pytest

from travelmate import config


@pytest.fixture(autouse=True)
def offline_by_default(monkeypatch):
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "DUFFEL_STAYS_ENABLED", False)
    monkeypatch.setattr(config, "LITEAPI_KEY", "")
