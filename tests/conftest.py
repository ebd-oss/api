from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest

from app.config import get_settings
from app.database import reset_engine


@pytest.fixture()
def temp_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.delenv("DATABASE_ENCRYPTION_KEY", raising=False)
    get_settings.cache_clear()
    reset_engine()
    yield db_path
    reset_engine()
    get_settings.cache_clear()
