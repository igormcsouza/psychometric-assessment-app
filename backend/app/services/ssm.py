"""SSM Parameter Store access for runtime secrets.

Used in AWS Lambda when ``OPENAI_API_KEY_SSM_PARAM`` is configured so the
OpenAI API key is never stored as a plaintext Lambda environment variable.
Local development continues to read ``OPENAI_API_KEY`` directly from the
environment without calling AWS.
"""

from __future__ import annotations

import logging
import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)

DEFAULT_AWS_REGION = "sa-east-1"

_cache: dict[str, str] = {}


def get_secret_parameter(name: str) -> str | None:
    """Fetch a SecureString parameter's decrypted value, caching the result.

    Returns ``None`` (rather than raising) when the parameter is missing or
    SSM is unreachable, so callers can fall back gracefully.
    """
    if name in _cache:
        return _cache[name]

    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or DEFAULT_AWS_REGION
    client = boto3.client("ssm", region_name=region)
    try:
        response = client.get_parameter(Name=name, WithDecryption=True)
    except (ClientError, BotoCoreError):
        logger.exception("SSM get_parameter failed name=%s", name)
        return None

    value = response["Parameter"]["Value"]
    _cache[name] = value
    return value
