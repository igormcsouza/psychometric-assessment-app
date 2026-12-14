# Backend

This backend is managed with `uv`.

## Setup

```bash
uv sync
```

## Run the API

```bash
uv run uvicorn app.main:app --reload
```

## Run tests

```bash
uv run pytest
```

## AI insights

The backend can call OpenAI for richer narrative insights when an API key is configured:
- **Local development:** set `OPENAI_API_KEY` directly in your environment or root `.env`.
- **AWS Lambda:** set `OPENAI_API_KEY_SSM_PARAM` (for example `/shared/openai-api-key`) to fetch and cache the decrypted `SecureString` from AWS SSM Parameter Store at cold start via `boto3`, keeping the raw secret out of Lambda environment variables.

If the key is missing, SSM is unreachable, or the OpenAI request fails, the API falls back to deterministic summaries.
