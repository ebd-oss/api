from __future__ import annotations

import importlib
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app
from app.config import Settings, get_settings


def _run_python(code: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _sqlcipher_unavailable_reason() -> str | None:
    try:
        sqlcipher = importlib.import_module("sqlcipher3.dbapi2")
    except Exception as exc:
        return f"sqlcipher3 driver not available: {exc}"

    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / "probe.db"
        try:
            connection = sqlcipher.connect(str(db_path))
            cursor = connection.cursor()
            cursor.execute("PRAGMA key='probe-key'")
            cursor.execute("CREATE TABLE probe(value TEXT)")
            connection.commit()
            cursor.close()
            connection.close()

            plain = sqlite3.connect(db_path)
            try:
                plain.execute("SELECT * FROM probe").fetchall()
            except sqlite3.DatabaseError:
                pass
            else:
                return "SQLCipher probe database was readable by plain sqlite3"
            finally:
                plain.close()
        except Exception as exc:
            return f"SQLCipher not usable here: {exc}"
    return None


def test_docs_and_openapi_serve(temp_db_path: Path) -> None:
    get_settings.cache_clear()
    from app.database import reset_engine

    reset_engine()
    with TestClient(app) as client:
        docs = client.get("/docs")
        openapi = client.get("/openapi.json")
        assert docs.status_code == 200
        assert openapi.status_code == 200
    reset_engine()


def test_settings_load() -> None:
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.ENVIRONMENT in ("development", "test", "production")


def test_production_fails_fast_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("DATABASE_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("IDENTITY_HASH_PEPPER", raising=False)
    with pytest.raises(ValueError):
        Settings()


def test_engine_connects_with_foreign_keys_on(temp_db_path: Path) -> None:
    from app.database import get_engine_cached, reset_engine

    reset_engine()
    engine = get_engine_cached()
    try:
        with engine.connect() as conn:
            result = conn.exec_driver_sql("PRAGMA foreign_keys")
            fk = result.fetchone()
            assert fk is not None
            assert fk[0] == 1
    finally:
        reset_engine()


def test_encrypted_engine_unreadable_by_plain_sqlite(tmp_path: Path) -> None:
    reason = _sqlcipher_unavailable_reason()
    if reason is not None:
        pytest.skip(reason)

    db_path = tmp_path / "encrypted.db"
    env = os.environ.copy()
    env.update(
        {
            "ENVIRONMENT": "development",
            "DATABASE_URL": f"sqlite:///{db_path}",
            "DATABASE_ENCRYPTION_KEY": "test-key",
        }
    )
    code = r"""
from app.config import get_settings
from app.database import reset_engine, get_engine_cached
get_settings.cache_clear()
reset_engine()
engine = get_engine_cached()
with engine.connect() as conn:
    conn.exec_driver_sql("CREATE TABLE secret_data(value TEXT)")
    conn.exec_driver_sql("INSERT INTO secret_data(value) VALUES ('top-secret')")
    conn.commit()
reset_engine()
print('ok')
"""
    proc = _run_python(code, env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert db_path.exists()

    conn = sqlite3.connect(db_path)
    try:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("SELECT name FROM sqlite_master").fetchall()
    finally:
        conn.close()


def test_wrong_key_fails_and_right_key_round_trips(tmp_path: Path) -> None:
    reason = _sqlcipher_unavailable_reason()
    if reason is not None:
        pytest.skip(reason)

    db_path = tmp_path / "roundtrip.db"
    base_env = os.environ.copy()
    base_env.update(
        {
            "ENVIRONMENT": "development",
            "DATABASE_URL": f"sqlite:///{db_path}",
        }
    )

    create_code = r"""
from app.config import get_settings
from app.database import reset_engine, get_engine_cached
get_settings.cache_clear()
reset_engine()
engine = get_engine_cached()
with engine.connect() as conn:
    conn.exec_driver_sql("CREATE TABLE items(name TEXT)")
    conn.exec_driver_sql("INSERT INTO items(name) VALUES ('alpha')")
    conn.commit()
reset_engine()
print('created')
"""
    env_right = base_env.copy()
    env_right["DATABASE_ENCRYPTION_KEY"] = "correct-key"
    proc = _run_python(create_code, env_right)
    assert proc.returncode == 0, proc.stdout + proc.stderr

    wrong_code = r"""
from app.config import get_settings
from app.database import reset_engine, get_engine_cached
get_settings.cache_clear()
reset_engine()
try:
    get_engine_cached()
except Exception as e:
    print(type(e).__name__)
    raise SystemExit(0)
raise SystemExit(2)
"""
    env_wrong = base_env.copy()
    env_wrong["DATABASE_ENCRYPTION_KEY"] = "wrong-key"
    proc_wrong = _run_python(wrong_code, env_wrong)
    assert proc_wrong.returncode == 0, proc_wrong.stdout + proc_wrong.stderr
    assert proc_wrong.stdout.strip() != ""

    read_code = r"""
from app.config import get_settings
from app.database import reset_engine, get_engine_cached
get_settings.cache_clear()
reset_engine()
engine = get_engine_cached()
with engine.connect() as conn:
    row = conn.exec_driver_sql("SELECT name FROM items").fetchone()
    print(row[0])
reset_engine()
"""
    proc_right = _run_python(read_code, env_right)
    assert proc_right.returncode == 0, proc_right.stdout + proc_right.stderr
    assert proc_right.stdout.strip().splitlines()[-1] == "alpha"


def test_production_requires_key_and_driver(tmp_path: Path) -> None:
    db_path = tmp_path / "prod.db"
    base_env = os.environ.copy()
    base_env.update(
        {
            "ENVIRONMENT": "production",
            "DATABASE_URL": f"sqlite:///{db_path}",
            "JWT_SECRET_KEY": "x",
            "IDENTITY_HASH_PEPPER": "y",
        }
    )

    env_missing_key = base_env.copy()
    env_missing_key.pop("DATABASE_ENCRYPTION_KEY", None)
    code = r"""
from app.config import get_settings
from app.database import reset_engine, get_engine_cached
get_settings.cache_clear()
reset_engine()
try:
    get_settings()
    get_engine_cached()
except Exception:
    raise SystemExit(0)
raise SystemExit(2)
"""
    proc = _run_python(code, env_missing_key)
    assert proc.returncode == 0, proc.stdout + proc.stderr

    env_missing_driver = base_env.copy()
    env_missing_driver["DATABASE_ENCRYPTION_KEY"] = "prod-key"
    blocker = tmp_path / "blocker"
    pkg = blocker / "sqlcipher3"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "dbapi2.py").write_text("raise ImportError('blocked by test')\n")
    env_missing_driver["PYTHONPATH"] = (
        str(blocker) + os.pathsep + env_missing_driver.get("PYTHONPATH", "")
    )
    driver_code = r"""
from app.config import get_settings
from app.database import reset_engine, get_engine_cached
get_settings.cache_clear()
reset_engine()
try:
    get_engine_cached()
except Exception:
    raise SystemExit(0)
raise SystemExit(2)
"""
    proc2 = _run_python(driver_code, env_missing_driver)
    assert proc2.returncode == 0, proc2.stdout + proc2.stderr
