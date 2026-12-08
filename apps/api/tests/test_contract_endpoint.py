import json

import pandas as pd
import pytest

from app import main
from app.config import MAX_BYTES


def test_contract_endpoint_returns_contract(asgi_request) -> None:
    response = asgi_request(
        main.app,
        "POST",
        "/api/contract",
        files={"file": ("sample.csv", b"Age,City\n25,Oslo\n,Oslo\n", "text/csv")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "sample.csv"
    assert body["profile"]["rows_profiled"] == 2
    assert body["contract"]["columns"]["Age"]["max_null_pct"] == 52.0
    assert body["contract"]["columns"]["City"]["dtype"] in {"object", "str", "string"}


def test_contract_check_endpoint_reports_drift(asgi_request) -> None:
    contract = {
        "version": 1,
        "columns": {
            "Age": {"dtype": "int64", "max_null_pct": 0.0},
            "City": {"dtype": "object", "max_null_pct": 0.0},
        },
    }
    response = asgi_request(
        main.app,
        "POST",
        "/api/contract/check",
        data={"contract": json.dumps(contract)},
        files={"file": ("new.csv", b"Age,City,Score\n1,,10\n", "text/csv")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["result"]["passed"] is False
    types = {issue["type"] for issue in body["result"]["issues"]}
    assert {"nulls_up", "new_column"}.issubset(types)


def test_contract_check_rejects_invalid_contract_json(asgi_request) -> None:
    response = asgi_request(
        main.app,
        "POST",
        "/api/contract/check",
        data={"contract": "{not json}"},
        files={"file": ("new.csv", b"Age,City\n1,A\n", "text/csv")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_CONTRACT"


def test_contract_endpoint_rejects_oversized_file(asgi_request, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import profile

    monkeypatch.setattr(profile, "MAX_BYTES", 10)
    response = asgi_request(
        main.app,
        "POST",
        "/api/contract",
        files={"file": ("big.csv", b"Age,City\n1234567890,Oslo\n", "text/csv")},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_contract_check_rejects_non_csv(asgi_request) -> None:
    response = asgi_request(
        main.app,
        "POST",
        "/api/contract/check",
        data={"contract": json.dumps({"columns": {"Age": {"dtype": "int64", "max_null_pct": 0}}})},
        files={"file": ("notes.txt", b"Age\n1\n", "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_FILE_TYPE"
