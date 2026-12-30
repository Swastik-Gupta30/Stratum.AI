"""The only place that talks to the AI providers: Groq for all that is written, Cohere to sort
passages.

Every failure raises AIError with a message a user can act on. Nothing here ever
returns a placeholder value in place of an answer. Good replies are saved, so asking the
same question again costs nothing.
"""

import hashlib
import json
from functools import lru_cache
from typing import Any, TypeVar

import groq
import httpx
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from pydantic import BaseModel, ValidationError

from caace.config import get_settings

Answer = TypeVar("Answer", bound=BaseModel)

# Groq counts this towards the limit per minute, so it is as small as the answers allow.
MAX_ANSWER_TOKENS = 2500


class AIError(Exception):
    """The AI provider could not give a usable answer."""


class UnusableAnswer(AIError):
    """The AI answered, but not in the expected format. Often the answer was too long."""

    def __init__(self) -> None:
        super().__init__("The AI's answer didn't have the expected format.")


@lru_cache
def _client() -> groq.AsyncGroq:
    return groq.AsyncGroq(
        api_key=get_settings().groq_api_key.get_secret_value(),
        timeout=60,
        # When the limit per minute is reached, the client waits as long as Groq asks, up to 60 s.
        max_retries=4,
    )


def _no_such_model(model: str) -> str:
    setting = "LLM_MODEL" if model == get_settings().llm_model else "CRITIC_MODEL"
    return f'Groq has no model named "{model}". Check {setting} in .env.'


def _explain(error: groq.GroqError, model: str) -> str:
    match error:
        case groq.AuthenticationError() | groq.PermissionDeniedError():
            return "Groq rejected the API key. Check GROQ_API_KEY in .env."
        case groq.NotFoundError():
            return _no_such_model(model)
        case groq.RateLimitError():
            return "The Groq usage limit is reached. Wait a while, then try again."
        case groq.APIConnectionError():  # includes timeouts
            return "Groq can't be reached. Check the internet connection."
        case groq.APIStatusError():
            return f"Groq returned an error (HTTP {error.status_code})."
        case _:
            return "The request to Groq failed."


async def check_models() -> None:
    """Raise AIError unless the key works and both models exist. Generates no text."""
    try:
        # Not models.retrieve(): it escapes the "/" in names like openai/gpt-oss-120b,
        # and Groq then answers that the model doesn't exist.
        models = await _client().with_options(timeout=5, max_retries=0).models.list()
    except groq.GroqError as error:
        raise AIError(_explain(error, "")) from error
    known = {model.id for model in models.data}
    for wanted in (get_settings().llm_model, get_settings().critic_model):
        if wanted not in known:
            raise AIError(_no_such_model(wanted))


async def ask(
    connection: AsyncConnection[DictRow],
    system: str,
    user: str,
    answer: type[Answer],
    *,
    model: str | None = None,
    max_tokens: int = MAX_ANSWER_TOKENS,
) -> Answer:
    """Ask one question and get back a validated `answer` object. `model` is LLM_MODEL if not given.

    Strict mode needs every field of `answer` to be required and
    `model_config = ConfigDict(extra="forbid")`.
    """
    model = model or get_settings().llm_model
    question: dict[str, Any] = {
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": answer.__name__,
                "strict": True,
                "schema": answer.model_json_schema(),
            },
        },
    }
    key = _key(model, question)
    if saved := await _saved(connection, key):
        return _validate(saved, answer)

    try:
        reply = await _client().chat.completions.create(
            model=model,
            temperature=0,
            reasoning_effort="low",
            max_completion_tokens=max_tokens,
            **question,
        )
    except groq.GroqError as error:
        if isinstance(error, groq.BadRequestError) and "json_validate_failed" in str(error.body):
            raise UnusableAnswer from error
        raise AIError(_explain(error, model)) from error

    text = (reply.choices[0].message.content if reply.choices else None) or ""
    valid = _validate(text, answer)
    used = (reply.usage.prompt_tokens, reply.usage.completion_tokens) if reply.usage else (0, 0)
    await _save(connection, key, model, text, *used)
    return valid


async def _saved(connection: AsyncConnection[DictRow], key: str) -> str | None:
    cursor = await connection.execute("SELECT reply FROM ai_replies WHERE key = %s", [key])
    row = await cursor.fetchone()
    return row["reply"] if row else None


async def _save(
    connection: AsyncConnection[DictRow], key: str, model: str, reply: str, read: int, wrote: int
) -> None:
    await connection.execute(
        """INSERT INTO ai_replies (key, model, reply, prompt_tokens, completion_tokens)
           VALUES (%s, %s, %s, %s, %s) ON CONFLICT (key) DO NOTHING""",
        [key, model, reply, read, wrote],
    )


def _key(model: str, question: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([model, question], sort_keys=True).encode()).hexdigest()


def _validate(text: str, answer: type[Answer]) -> Answer:
    try:
        return answer.model_validate(json.loads(text))
    except (ValueError, ValidationError) as error:
        raise UnusableAnswer from error


# ---- Cohere ----


@lru_cache
def _cohere() -> httpx.AsyncClient:
    settings = get_settings()
    return httpx.AsyncClient(
        base_url=settings.cohere_base_url,
        headers={"Authorization": f"Bearer {settings.cohere_api_key.get_secret_value()}"},
        timeout=20,
    )


def _explain_cohere(status: int, model: str) -> str:
    match status:
        case 401 | 403 | 498:
            return "Cohere rejected the API key. Check COHERE_API_KEY in .env."
        case 404:
            return f'Cohere has no model named "{model}". Check RERANK_MODEL in .env.'
        case 429:
            return "The Cohere usage limit is reached."
        case _:
            return f"Cohere returned an error (HTTP {status})."


async def rerank(connection: AsyncConnection[DictRow], query: str, texts: list[str]) -> list[int]:
    """The places of the texts in the list, the one that answers the query best first."""
    settings = get_settings()
    if not settings.cohere_api_key.get_secret_value():
        raise AIError("There is no COHERE_API_KEY in .env.")
    model = settings.rerank_model
    question = {"query": query, "documents": texts}
    key = _key(model, question)
    if saved := await _saved(connection, key):
        return list(json.loads(saved))
    try:
        reply = await _cohere().post("/v2/rerank", json={"model": model, **question})
    except httpx.HTTPError as error:  # includes timeouts
        raise AIError("Cohere can't be reached.") from error
    if reply.status_code != 200:
        raise AIError(_explain_cohere(reply.status_code, model))
    try:
        body = reply.json()
        order = [result["index"] for result in body["results"]]
        complete = sorted(order) == list(range(len(texts)))
    except (ValueError, LookupError, TypeError) as error:
        raise UnusableAnswer from error
    if not complete:
        raise UnusableAnswer
    used = (body.get("meta") or {}).get("billed_units") or {}
    await _save(connection, key, model, json.dumps(order), int(used.get("input_tokens") or 0), 0)
    return order
