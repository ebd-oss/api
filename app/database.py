import importlib
import logging
from collections.abc import Generator
from pathlib import Path
from typing import Any, cast

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import ConnectionPoolEntry
from sqlmodel import Session, create_engine

from app.config import get_settings

logger = logging.getLogger(__name__)


def _quote_sqlite_value(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _resolve_sqlite_db_path(database_url: str) -> Path | None:
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return None
    raw_path = database_url[len(prefix) :]
    if raw_path in {"", ":memory:"}:
        return None
    if raw_path.startswith("file:"):
        return None
    return Path(raw_path).expanduser().resolve()


def _is_encrypted_sqlite_file(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    header = path.read_bytes()[:16]
    return header != b"SQLite format 3\x00"


def _load_sqlcipher_module() -> Any:
    try:
        return importlib.import_module("sqlcipher3.dbapi2")
    except Exception as exc:
        if get_settings().ENVIRONMENT == "production":
            raise RuntimeError(
                "SQLCipher driver is required in production when DATABASE_ENCRYPTION_KEY is set"
            ) from exc
        raise RuntimeError(
            "DATABASE_ENCRYPTION_KEY is set but sqlcipher3 driver is unavailable"
        ) from exc


def _validate_sqlcipher_connection(dbapi_connection: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("SELECT count(*) FROM sqlite_master")
        cursor.fetchone()
    finally:
        cursor.close()


def _create_sqlcipher_creator(database_url: str, key: str) -> Any:
    db_path = _resolve_sqlite_db_path(database_url)
    if db_path is None:
        raise RuntimeError(
            "SQLCipher requires a file-backed sqlite DATABASE_URL (not :memory: or URI forms)"
        )

    sqlcipher = _load_sqlcipher_module()
    quoted_key = _quote_sqlite_value(key)

    def creator() -> Any:
        connection = sqlcipher.connect(str(db_path), check_same_thread=False)
        cursor = connection.cursor()
        try:
            cursor.execute(f"PRAGMA key = {quoted_key}")
            cursor.execute("SELECT count(*) FROM sqlite_master")
            cursor.fetchone()
        except Exception:
            connection.close()
            raise
        finally:
            cursor.close()
        return connection

    return creator


def _configure_connection(
    dbapi_connection: Any,
    _connection_record: ConnectionPoolEntry,
) -> None:
    if get_settings().ENVIRONMENT == "production" and not get_settings().DATABASE_ENCRYPTION_KEY:
        raise RuntimeError("DATABASE_ENCRYPTION_KEY is required in production")

    if get_settings().DATABASE_ENCRYPTION_KEY:
        _validate_sqlcipher_connection(dbapi_connection)

    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        journal_mode = get_settings().DATABASE_JOURNAL_MODE.upper()
        allowed = {"WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY", "OFF"}
        if journal_mode not in allowed:
            raise RuntimeError(
                f"Unsupported DATABASE_JOURNAL_MODE: {get_settings().DATABASE_JOURNAL_MODE}"
            )
        cursor.execute(f"PRAGMA journal_mode={journal_mode}")
    finally:
        cursor.close()


def _log_plain_sqlite_warning(database_url: str) -> None:
    if get_settings().DATABASE_ENCRYPTION_KEY:
        return
    db_path = _resolve_sqlite_db_path(database_url)
    if db_path and _is_encrypted_sqlite_file(db_path):
        raise RuntimeError(
            "Encrypted SQLite database detected but DATABASE_ENCRYPTION_KEY is not set"
        )
    if get_settings().ENVIRONMENT == "production":
        raise RuntimeError("DATABASE_ENCRYPTION_KEY is required in production")
    logger.warning("DATABASE_ENCRYPTION_KEY not set; using plain SQLite (non-production only)")


def get_engine() -> Engine:
    database_url = get_settings().DATABASE_URL
    connect_args = {"check_same_thread": False}

    encryption_key = get_settings().DATABASE_ENCRYPTION_KEY
    if encryption_key:
        creator = _create_sqlcipher_creator(database_url, encryption_key)
        engine = create_engine("sqlite://", creator=creator, echo=False)
    else:
        _log_plain_sqlite_warning(database_url)
        engine = create_engine(database_url, connect_args=connect_args, echo=False)

    event.listen(engine, "connect", _configure_connection)

    with engine.connect() as connection:
        if get_settings().DATABASE_ENCRYPTION_KEY:
            _validate_sqlcipher_connection(connection.connection.dbapi_connection)

    return engine


_engine: Engine | None = None


def get_engine_cached() -> Engine:
    global _engine
    if _engine is None:
        _engine = get_engine()
    return _engine


def reset_engine() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


class _EngineProxy:
    def __getattr__(self, name: str) -> Any:
        return getattr(get_engine_cached(), name)


engine = cast(Engine, _EngineProxy())


def get_session() -> Generator[Session, None, None]:
    with Session(get_engine_cached()) as session:
        yield session
