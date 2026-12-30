"""Settings, read from environment variables. See .env.example."""

import sys
from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, StringConstraints, ValidationError
from pydantic_settings import BaseSettings

Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

EMPTY = {"missing", "string_too_short", "too_short"}


class Settings(BaseSettings):
    database_url: Required
    groq_api_key: Annotated[SecretStr, Field(min_length=1)]
    llm_model: Required = "openai/gpt-oss-120b"
    # Another model than the first: it sees other mistakes, and has a limit of its own at Groq.
    critic_model: Required = "qwen/qwen3.8-27b"
    # Without a key, searches work without this last step and say so.
    cohere_api_key: SecretStr = SecretStr("")
    rerank_model: Required = "rerank-v5.0-pro"
    cohere_base_url: Required = "https://api.cohere.com"


@lru_cache
def get_settings() -> Settings:
    """Load settings, or stop the program with a readable list of what is wrong."""
    try:
        return Settings()  # type: ignore[call-arg]  # values come from the environment
    except ValidationError as error:
        problems = "\n".join(
            f"  {str(e['loc'][0]).upper()}: {'missing' if e['type'] in EMPTY else e['msg']}"
            for e in error.errors()
        )
        sys.exit(f"CAACE can't start. Fix these settings in .env (see .env.example):\n{problems}")
