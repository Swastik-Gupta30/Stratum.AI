"""The only place that talks to the AI provider.

Every failure raises AIError with a message a user can act on. Nothing here ever
returns a placeholder value in place of an answer.
"""

import json
from functools import lru_cache
from typing import TypeVar

import groq
from pydantic import BaseModel, ValidationError

from caace.config import get_settings

Answer = TypeVar("Answer", bound=BaseModel)


class AIError(Exception):
    """The AI provider could not give a usable answer."""


@lru_cache
def _client() -> groq.AsyncGroq:
    return groq.AsyncGroq(
        api_key=get_settings().groq_api_key.get_secret_value(), timeout=60, max_retries=2
    )


def _no_such_model() -> str:
    return f'Groq has no model named "{get_settings().llm_model}". Check LLM_MODEL in .env.'


def _explain(error: groq.GroqError) -> str:
    match error:
        case groq.AuthenticationError() | groq.PermissionDeniedError():
            return "Groq rejected the API key. Check GROQ_API_KEY in .env."
        case groq.NotFoundError():
            return _no_such_model()
        case groq.RateLimitError():
            return "The Groq usage limit is reached. Wait a while, then try again."
        case groq.APIConnectionError():  # includes timeouts
            return "Groq can't be reached. Check the internet connection."
        case groq.APIStatusError():
            return f"Groq returned an error (HTTP {error.status_code})."
        case _:
            return "The request to Groq failed."


async def check_model() -> None:
    """Raise AIError unless the key works and the model exists. Generates no text."""
    try:
        # Not models.retrieve(): it escapes the "/" in names like openai/gpt-oss-120b,
        # and Groq then answers that the model doesn't exist.
        models = await _client().with_options(timeout=5, max_retries=0).models.list()
    except groq.GroqError as error:
        raise AIError(_explain(error)) from error
    if get_settings().llm_model not in {model.id for model in models.data}:
        raise AIError(_no_such_model())


async def ask(system: str, user: str, answer: type[Answer]) -> Answer:
    """Ask one question and get back a validated `answer` object.

    Strict mode needs every field of `answer` to be required and
    `model_config = ConfigDict(extra="forbid")`.
    """
    try:
        reply = await _client().chat.completions.create(
            model=get_settings().llm_model,
            temperature=0,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": answer.__name__,
                    "strict": True,
                    "schema": answer.model_json_schema(),
                },
            },
        )
    except groq.GroqError as error:
        raise AIError(_explain(error)) from error

    try:
        return answer.model_validate(json.loads(reply.choices[0].message.content or ""))
    except (IndexError, ValueError, ValidationError) as error:
        raise AIError("The AI's answer didn't have the expected format.") from error
