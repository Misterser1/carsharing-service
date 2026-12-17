"""Подключение к PostgreSQL: повторные попытки и поведение приложения при недоступной БД.

Тест с настоящей СУБД запускается, если задан TEST_DATABASE_URL
(тестовая БД готовится скриптом scripts/prepare_test_db.sh).
"""

import logging
import os

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from app.core.config import Settings
from app.core.database import Database, DatabaseUnavailableError
from app.main import create_app


@pytest.fixture
def unreachable(settings: Settings) -> Settings:
    # на порту 1 никто не слушает — соединение сразу отклоняется
    return settings.model_copy(update={"db_host": "127.0.0.1", "db_port": 1})


def test_connect_retries_then_fails(unreachable, caplog):
    caplog.set_level(logging.WARNING, logger="app.core.database")

    with pytest.raises(DatabaseUnavailableError, match="after 3 attempts"):
        Database.connect(unreachable, attempts=3, backoff_seconds=0)

    retries = [r.getMessage() for r in caplog.records if "attempt" in r.getMessage()]
    assert len(retries) == 2  # после третьей, последней попытки — уже ошибка, а не повтор
    assert retries[0].startswith("[DATABASE] attempt 1/3 to 127.0.0.1:1 failed")


def test_password_not_in_error_message(unreachable):
    with pytest.raises(DatabaseUnavailableError) as exc:
        Database.connect(unreachable, attempts=1)

    assert "test_password" not in str(exc.value)


def test_app_does_not_start_without_database(unreachable):
    app = create_app(unreachable.model_copy(update={"db_connect_attempts": 1}))
    with pytest.raises(DatabaseUnavailableError):
        # вход в контекст запускает lifespan, то есть подключение к БД при старте
        with TestClient(app):
            pass


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="нужна настоящая PostgreSQL")
def test_real_database():
    url = conninfo_to_dict(os.environ["TEST_DATABASE_URL"])
    settings = Settings(
        _env_file=None,
        db_host=url["host"],
        db_port=int(url.get("port", 5432)),
        db_user=url["user"],
        db_password=url["password"],
        db_name=url["dbname"],
        db_max_conns=3,
        jwt_secret="x" * 32,
    )
    database = Database.connect(settings, attempts=1)
    try:
        assert database.ping()
        assert database.pool.max_size == 3
    finally:
        database.close()
