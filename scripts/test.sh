#!/usr/bin/env bash
# Все тесты одной командой: модульные, HTTP (ЛР8, ЛР9), интеграционные и сквозной (ЛР10).
# Поднимает БД в Docker, готовит тестовую базу <DB_NAME>_test с миграциями и запускает pytest.
#
#   bash scripts/test.sh            # все тесты
#   bash scripts/test.sh -k e2e -v  # аргументы передаются в pytest
set -euo pipefail
cd "$(dirname "$0")/.."

# вывод подготовки показываем только при ошибке
if ! prepare_log=$(bash scripts/prepare_test_db.sh 2>&1); then
    echo "$prepare_log" >&2
    exit 1
fi

set -a
# shellcheck disable=SC1091
. ./.env
set +a
export TEST_DATABASE_URL="postgresql://${DB_USER}:${DB_PASSWORD}@localhost:${DB_HOST_PORT:-5432}/${DB_NAME}_test"

# интерпретатор из .venv, если он есть (README: python -m venv .venv), иначе активированный
PYTHON=".venv/bin/python"
[ -x "$PYTHON" ] || PYTHON=python

# переменные из .env не должны влиять на тесты настроек — оставляем только TEST_DATABASE_URL
exec env -i PATH="$PATH" HOME="$HOME" TEST_DATABASE_URL="$TEST_DATABASE_URL" \
    "$PYTHON" -m pytest "$@"
