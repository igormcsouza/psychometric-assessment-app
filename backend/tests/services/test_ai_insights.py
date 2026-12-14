"""Unit tests for OpenAI API key resolution (SSM vs env var) and Lambda warmup."""

from __future__ import annotations

import lambda_function
from app.services import ai_insights
from app.services.interpretation import interpret_scores


SAMPLE_SCORES = {
    "openness": 82,
    "conscientiousness": 74,
    "extraversion": 67,
    "agreeableness": 88,
    "neuroticism": 31,
}


def test_get_openai_api_key_reads_from_ssm_when_param_set(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY_SSM_PARAM", "/shared/openai-api-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    seen_names: list[str] = []

    def fake_get_secret(name: str) -> str | None:
        seen_names.append(name)
        return "  sk-from-ssm  "

    monkeypatch.setattr(ai_insights, "get_secret_parameter", fake_get_secret)

    assert ai_insights._get_openai_api_key() == "sk-from-ssm"
    assert seen_names == ["/shared/openai-api-key"]


def test_get_openai_api_key_does_not_fallback_to_env_when_ssm_param_set(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY_SSM_PARAM", "/shared/openai-api-key")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-plaintext-ignored")
    monkeypatch.setattr(ai_insights, "get_secret_parameter", lambda name: None)

    assert ai_insights._get_openai_api_key() is None


def test_get_openai_api_key_treats_blank_ssm_value_as_none(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY_SSM_PARAM", "/shared/openai-api-key")
    monkeypatch.setattr(ai_insights, "get_secret_parameter", lambda name: "   ")

    assert ai_insights._get_openai_api_key() is None


def test_get_openai_api_key_uses_env_var_when_ssm_param_unset(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY_SSM_PARAM", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-local-dev")

    called = False

    def fail_if_called(name: str) -> str | None:
        nonlocal called
        called = True
        return "should-not-be-called"

    monkeypatch.setattr(ai_insights, "get_secret_parameter", fail_if_called)

    assert ai_insights._get_openai_api_key() == "sk-local-dev"
    assert not called


def test_interpret_scores_uses_deterministic_fallback_when_ssm_fails(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY_SSM_PARAM", "/shared/openai-api-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(ai_insights, "get_secret_parameter", lambda name: None)

    result = interpret_scores(SAMPLE_SCORES)

    assert result["insight_source"] == "deterministic"
    assert len(result["trait_insights"]) == 5


def test_lambda_warm_secrets_fetches_configured_ssm_param(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY_SSM_PARAM", "/shared/openai-api-key")
    seen_names: list[str] = []
    monkeypatch.setattr(
        lambda_function,
        "get_secret_parameter",
        lambda name: seen_names.append(name) or "sk-warmed",
    )

    lambda_function._warm_secrets()

    assert seen_names == ["/shared/openai-api-key"]


def test_lambda_warm_secrets_skips_when_ssm_param_unset(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY_SSM_PARAM", raising=False)
    seen_names: list[str] = []
    monkeypatch.setattr(
        lambda_function,
        "get_secret_parameter",
        lambda name: seen_names.append(name) or "sk-warmed",
    )

    lambda_function._warm_secrets()

    assert seen_names == []
