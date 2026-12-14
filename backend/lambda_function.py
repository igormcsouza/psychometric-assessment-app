from __future__ import annotations

import os

from mangum import Mangum

from app.main import app
from app.services.ssm import get_secret_parameter


def _warm_secrets() -> None:
    ssm_param = os.getenv("OPENAI_API_KEY_SSM_PARAM", "").strip()
    if ssm_param:
        get_secret_parameter(ssm_param)


_warm_secrets()

handler = Mangum(app)
