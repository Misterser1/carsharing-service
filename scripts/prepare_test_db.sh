#!/usr/bin/env bash
# Готовит тестовую БД для интеграционных тестов репозиториев:
# создаёт базу <DB_NAME>_test в контейнере db и применяет к ней все миграции.
# В конце печатает строку TEST_DATABASE_URL для запуска pytest.
#
#   bash scripts/prepare_test_db.sh
#   export TEST_DATABASE_URL=...      # строка из вывода
#   pytest tests/integration -v
set -euo pipefail
cd "$(dirname "$0")/.."

set -a
# shellcheck disable=SC1091
. ./.env
set +a

TEST_DB="${DB_NAME}_test"

docker compose up -d --wait db

if ! docker compose exec -T db psql -U "$DB_USER" -d "$DB_NAME" -tAc \
    "SELECT 1 FROM pg_database WHERE datname = '${TEST_DB}'" | grep -q 1; then
    docker compose exec -T db createdb -U "$DB_USER" "$TEST_DB"
    echo "Создана база ${TEST_DB}"
fi

# строку подключения задаём явно: у сервиса migrate в entrypoint указана рабочая база
docker compose run --rm --entrypoint migrate migrate \
    -path=/migrations \
    -database "postgres://${DB_USER}:${DB_PASSWORD}@db:5432/${TEST_DB}?sslmode=disable" \
    up

echo
echo "export TEST_DATABASE_URL=postgresql://${DB_USER}:${DB_PASSWORD}@localhost:${DB_HOST_PORT:-5432}/${TEST_DB}"
