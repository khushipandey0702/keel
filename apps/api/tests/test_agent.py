import json
from types import SimpleNamespace

import pytest
from freelm import NoProvidersAvailable, ProviderError

from app.agent import parse_json, run_cleaning_agent
from app.errors import AppError

VALID_PLAN = {
    "observation": "Age has missing values.",
    "decisions": [
        {
            "column": "Age",
            "action": "fillna_median",
            "why": "The column is numeric.",
            "risk": "The median may hide unusual values.",
        }
    ],
    "code": "# Fill missing ages with the median.\ndf['Age'] = df['Age'].fillna(df['Age'].median())",
    "risks": ["The median may hide unusual values."],
    "student_explanation": "You can explain why the median is used.",
}


class FakeProvider:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(text=response, provider="fake-provider")


def test_parse_json_accepts_plain_object() -> None:
    assert parse_json(json.dumps(VALID_PLAN)) == VALID_PLAN


def test_parse_json_accepts_json_fence() -> None:
    fenced = f"```json\n{json.dumps(VALID_PLAN)}\n```"

    assert parse_json(fenced) == VALID_PLAN


def test_agent_repairs_invalid_json_once() -> None:
    provider = FakeProvider(["not json", json.dumps(VALID_PLAN)])

    plan, provider_name = run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert plan["decisions"][0]["action"] == "fillna_median"
    assert provider_name == "fake-provider"
    assert len(provider.calls) == 2
    assert all(call[1] == {"model": "chat:fast"} for call in provider.calls)


def test_agent_repairs_non_text_model_output() -> None:
    provider = FakeProvider([None, json.dumps(VALID_PLAN)])

    plan, _ = run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert plan["observation"] == VALID_PLAN["observation"]
    assert len(provider.calls) == 2


def test_agent_rejects_non_whitelisted_action() -> None:
    invalid_plan = {**VALID_PLAN, "decisions": [{**VALID_PLAN["decisions"][0], "action": "exec"}]}
    provider = FakeProvider([json.dumps(invalid_plan)])

    with pytest.raises(AppError, match="outside the allowed cleaning list") as error:
        run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert error.value.code == "AI_INVALID_PLAN"
    assert len(provider.calls) == 1


def test_agent_rejects_malformed_output_after_single_repair() -> None:
    provider = FakeProvider(["not json", "still not json"])

    with pytest.raises(AppError, match="after one repair attempt") as error:
        run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert error.value.code == "AI_INVALID_RESPONSE"
    assert len(provider.calls) == 2


@pytest.mark.parametrize(
    "provider_error",
    [
        ProviderError("fake", 503, "offline"),
        NoProvidersAvailable([]),
    ],
)
def test_agent_maps_provider_failures(provider_error: Exception) -> None:
    provider = FakeProvider([provider_error])

    with pytest.raises(AppError) as error:
        run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert error.value.code == "AI_UNAVAILABLE"
    assert error.value.status == 503
    assert error.value.retry is True


def test_agent_reports_missing_provider_configuration(monkeypatch) -> None:
    from app import agent

    for name in agent.AI_PROVIDER_KEY_NAMES:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(AppError) as error:
        run_cleaning_agent({"rows_profiled": 1})

    assert error.value.code == "AI_NOT_CONFIGURED"
    assert error.value.status == 503
    assert error.value.retry is False