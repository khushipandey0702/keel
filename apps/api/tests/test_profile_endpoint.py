import json
from pathlib import Path

import pytest

from app import main
from app.config import MAX_BYTES

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "messy.csv"
FAKE_PLAN = {
    "observation": "Age has missing values and the rows include a duplicate.",
    "decisions": [
        {
            "column": "Age",
            "action": "fillna_median",
            "why": "Age is numeric.",
            "risk": "The median may hide unusual values.",
        },
        {
            "column": "Salary",
            "action": "cast_numeric",
            "why": "Some values contain thousands separators.",
            "risk": "Invalid values become missing.",
        },
        {
            "column": "City",
            "action": "fillna_mode",
            "why": "City is categorical.",
            "risk": "The most frequent city is substituted.",
        },
        {
            "column": "Age",
            "action": "drop_duplicates",
            "why": "The sample contains an exact duplicate.",
            "risk": "Repeated rows may be meaningful.",
        },
    ],
    "code": "# Clean only the listed columns with safe operations.",
    "risks": ["Review substitutions before using the cleaned data."],
    "student_explanation": "You can review each suggested action before using it.",
}


@pytest.fixture
def fake_agent(monkeypatch: pytest.MonkeyPatch):
    calls = []

    def run(profile):
        calls.append(profile)
        return FAKE_PLAN, "fake-provider"

    monkeypatch.setattr(main, "run_cleaning_agent", run)
    return calls


def test_profile_endpoint_returns_profile_plan_and_preview(asgi_request, fake_agent) -> None:
    csv_bytes = FIXTURE_PATH.read_bytes()
    response = asgi_request(
        main.app,
        "POST",
        "/api/profile",
        files={"file": ("messy.csv", csv_bytes, "text/csv")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["profile"]["rows_profiled"] == 4
    assert body["plan"] == FAKE_PLAN
    assert body["preview"]["before"][0]["Salary"] == "50,000"
    assert body["preview"]["after"][0]["Salary"] == "50000"
    assert body["provider"] == "fake-provider"
    assert len(body["applied"]) == 4
    assert body["skipped"] == []
    assert len(fake_agent) == 1


def test_profile_endpoint_rejects_oversized_file(asgi_request, monkeypatch) -> None:
    def unexpected_agent_call(profile):
        pytest.fail("AI provider must not be called for an oversized file")

    monkeypatch.setattr(main, "run_cleaning_agent", unexpected_agent_call)
    oversized = b"x" * (MAX_BYTES + 1)

    response = asgi_request(
        main.app,
        "POST",
        "/api/profile",
        files={"file": ("large.csv", oversized, "text/csv")},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_profile_endpoint_rejects_non_csv(asgi_request, fake_agent) -> None:
    response = asgi_request(
        main.app,
        "POST",
        "/api/profile",
        files={"file": ("notes.txt", b"Age,City\n25,Oslo\n", "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_FILE_TYPE"
    assert fake_agent == []


def test_profile_endpoint_returns_clear_error_for_bad_csv(asgi_request, fake_agent) -> None:
    response = asgi_request(
        main.app,
        "POST",
        "/api/profile",
        files={"file": ("broken.csv", b"not a usable csv\n", "text/csv")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "BAD_CSV"
    assert fake_agent == []


def test_profile_endpoint_rejects_empty_file(asgi_request, fake_agent) -> None:
    response = asgi_request(
        main.app,
        "POST",
        "/api/profile",
        files={"file": ("empty.csv", b"", "text/csv")},
    )

    assert response.status_code == 400
    assert response.json()["error"] == {
        "code": "BAD_CSV",
        "message": "The file is empty.",
        "retry": False,
    }
    assert fake_agent == []