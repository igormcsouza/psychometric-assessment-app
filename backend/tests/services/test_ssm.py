"""Unit tests for the SSM Parameter Store helper (``app.services.ssm``)."""

from __future__ import annotations

import boto3
from botocore.exceptions import BotoCoreError
from botocore.stub import Stubber

from app.services import ssm


def _stubbed_ssm_client(region_name: str = "sa-east-1"):
    client = boto3.client(
        "ssm",
        region_name=region_name,
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    return client, Stubber(client)


def test_get_secret_parameter_returns_decrypted_value(monkeypatch):
    ssm._cache.clear()
    monkeypatch.setenv("AWS_REGION", "sa-east-1")

    client, stubber = _stubbed_ssm_client("sa-east-1")
    stubber.add_response(
        "get_parameter",
        {"Parameter": {"Name": "/shared/openai-api-key", "Value": "sk-test-secret"}},
        {"Name": "/shared/openai-api-key", "WithDecryption": True},
    )

    seen_regions: list[str] = []

    def fake_boto3_client(service_name: str, region_name: str):
        assert service_name == "ssm"
        seen_regions.append(region_name)
        return client

    monkeypatch.setattr(ssm.boto3, "client", fake_boto3_client)

    with stubber:
        assert ssm.get_secret_parameter("/shared/openai-api-key") == "sk-test-secret"

    assert seen_regions == ["sa-east-1"]


def test_get_secret_parameter_caches_value(monkeypatch):
    ssm._cache.clear()
    monkeypatch.setenv("AWS_REGION", "sa-east-1")

    client, stubber = _stubbed_ssm_client("sa-east-1")
    stubber.add_response(
        "get_parameter",
        {"Parameter": {"Name": "/shared/openai-api-key", "Value": "first-value"}},
        {"Name": "/shared/openai-api-key", "WithDecryption": True},
    )

    calls = 0

    def fake_boto3_client(service_name: str, region_name: str):
        nonlocal calls
        calls += 1
        return client

    monkeypatch.setattr(ssm.boto3, "client", fake_boto3_client)

    with stubber:
        assert ssm.get_secret_parameter("/shared/openai-api-key") == "first-value"
        # Second call must be served from the in-memory cache without another SSM call.
        assert ssm.get_secret_parameter("/shared/openai-api-key") == "first-value"

    assert calls == 1


def test_get_secret_parameter_returns_none_on_client_error_without_caching(monkeypatch):
    ssm._cache.clear()
    monkeypatch.setenv("AWS_REGION", "sa-east-1")

    client, stubber = _stubbed_ssm_client("sa-east-1")
    stubber.add_client_error(
        "get_parameter",
        service_error_code="ParameterNotFound",
        service_message="Parameter not found",
        expected_params={"Name": "/shared/missing", "WithDecryption": True},
    )
    stubber.add_response(
        "get_parameter",
        {"Parameter": {"Name": "/shared/missing", "Value": "recovered-secret"}},
        {"Name": "/shared/missing", "WithDecryption": True},
    )

    monkeypatch.setattr(ssm.boto3, "client", lambda service_name, region_name: client)

    with stubber:
        assert ssm.get_secret_parameter("/shared/missing") is None
        assert ssm.get_secret_parameter("/shared/missing") == "recovered-secret"


def test_get_secret_parameter_returns_none_on_botocore_error(monkeypatch):
    ssm._cache.clear()
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)

    seen_regions: list[str] = []

    class BrokenClient:
        def get_parameter(self, **kwargs):
            raise BotoCoreError()

    def fake_boto3_client(service_name: str, region_name: str):
        seen_regions.append(region_name)
        return BrokenClient()

    monkeypatch.setattr(ssm.boto3, "client", fake_boto3_client)

    assert ssm.get_secret_parameter("/shared/openai-api-key") is None
    assert seen_regions == [ssm.DEFAULT_AWS_REGION]
