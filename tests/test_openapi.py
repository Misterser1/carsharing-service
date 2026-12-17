"""ЛР10: openapi.yaml валиден и совпадает с реализацией (Ф6).

Сравнивается контракт из openapi.yaml со схемой, которую FastAPI строит по коду:
операции, коды ответов, поля тел запросов и ответов, параметры запроса.
"""

import re

import pytest
import yaml
from openapi_spec_validator import validate

from app.core.config import Settings
from app.main import create_app
from tests.conftest import DB_ENV

with open("openapi.yaml", encoding="utf-8") as f:
    SPEC = yaml.safe_load(f)

METHODS = {"get", "post", "put", "patch", "delete"}


@pytest.fixture(scope="module")
def code() -> dict:
    """Схема, которую FastAPI строит по коду (то, что видно на /docs)."""
    return create_app(Settings(_env_file=None, app_env="test", **DB_ENV)).openapi()


def deref(doc: dict, node: dict) -> dict:
    """Раскрывает $ref и allOf до объекта со списком properties и required."""
    while "$ref" in node:
        target = doc
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    if "allOf" in node:
        merged = {"properties": {}, "required": []}
        for part in node["allOf"]:
            sub = deref(doc, part)
            merged["properties"].update(sub.get("properties", {}))
            merged["required"] += sub.get("required", [])
        return merged
    return node


def operations(doc: dict) -> dict:
    # /vehicles/{vehicleId} и /vehicles/{vehicle_id} — один и тот же путь
    return {
        (method.upper(), re.sub(r"\{[^}]+\}", "{id}", path)): operation
        for path, item in doc["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    }


def body_schema(doc: dict, holder: dict | None) -> dict | None:
    if not holder or "content" not in deref(doc, holder):
        return None
    return deref(doc, deref(doc, holder)["content"]["application/json"]["schema"])


def test_spec_is_valid_openapi():
    validate(SPEC)  # то же, что проверка в Swagger Editor: синтаксис и семантика 3.0


def test_bearer_auth_and_error_codes_described():
    assert SPEC["components"]["securitySchemes"]["bearerAuth"]["scheme"] == "bearer"
    codes = deref(SPEC, SPEC["components"]["schemas"]["Error"])["properties"]["error"]
    enum = codes["properties"]["code"]["enum"]
    for code in ["VALIDATION_ERROR", "UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND", "CONFLICT"]:
        assert code in enum


def test_same_operations(code):
    assert sorted(operations(SPEC)) == sorted(operations(code))


def test_same_status_codes(code):
    spec_ops = operations(SPEC)
    for key, operation in operations(code).items():
        expected = {str(status) for status in spec_ops[key]["responses"]}
        assert set(operation["responses"]) == expected, key


def test_same_request_and_response_fields(code):
    spec_ops = operations(SPEC)
    for key, operation in operations(code).items():
        spec_op = spec_ops[key]
        actual = body_schema(code, operation.get("requestBody"))
        if actual:
            expected = body_schema(SPEC, spec_op["requestBody"])
            assert set(actual["properties"]) == set(expected["properties"]), key
            assert set(actual.get("required", [])) == set(expected.get("required", [])), key
        for status, response in operation["responses"].items():
            actual = body_schema(code, response)
            if status.startswith("2") and actual:
                spec_response = (
                    spec_op["responses"].get(status) or spec_op["responses"][int(status)]
                )
                expected = body_schema(SPEC, spec_response)
                assert set(actual["properties"]) == set(expected["properties"]), (key, status)


def test_same_query_parameters(code):
    spec_ops = operations(SPEC)
    for key, operation in operations(code).items():
        actual = {p["name"] for p in operation.get("parameters", []) if p["in"] == "query"}
        expected = {
            deref(SPEC, p)["name"]
            for p in spec_ops[key].get("parameters", [])
            if deref(SPEC, p)["in"] == "query"
        }
        assert actual == expected, key
