"""Shared fixtures. Every test gets its own Hearth database (never data/hearth.db) and its
own partner data folder (never data/partners/)."""

import pytest


@pytest.fixture(autouse=True)
def isolated_hearth_db(tmp_path, monkeypatch):
    monkeypatch.setenv("HEARTH_DB", str(tmp_path / "hearth.db"))
    return tmp_path / "hearth.db"


@pytest.fixture(autouse=True)
def isolated_partner_data(tmp_path, monkeypatch):
    monkeypatch.setenv("PARTNER_DATA_DIR", str(tmp_path / "partners"))
    return tmp_path / "partners"
