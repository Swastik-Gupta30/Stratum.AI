import httpx
import pytest
from pydantic import BaseModel, ConfigDict, SecretStr

from caace import ai
from tests import fake_groq


class Price(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price: str


def completion(content: str | None) -> httpx.Response:
    return httpx.Response(200, json=fake_groq.completion(content))


async def test_returns_the_validated_answer(connection, groq_replies):
    groq_replies.append(completion('{"price": "1800"}'))
    assert await ai.ask(connection, "system", "user", Price) == Price(price="1800")


@pytest.mark.parametrize(
    "content", [None, "", "not json", "0", "{}", '{"price": null}', '{"price": "1", "extra": 1}']
)
async def test_an_unusable_answer_is_an_error_not_a_value(connection, groq_replies, content):
    groq_replies.append(completion(content))
    with pytest.raises(ai.AIError, match="expected format"):
        await ai.ask(connection, "system", "user", Price)


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (httpx.Response(401), "GROQ_API_KEY"),
        (httpx.Response(404), 'no model named "test/model"'),
        (httpx.Response(429), "usage limit"),
        (httpx.Response(500), "HTTP 500"),
        (httpx.ConnectError("down"), "can't be reached"),
        (httpx.ReadTimeout("slow"), "can't be reached"),
    ],
)
async def test_provider_failures_explain_themselves(connection, groq_replies, reply, message):
    groq_replies.append(reply)
    with pytest.raises(ai.AIError, match=message):
        await ai.ask(connection, "system", "user", Price)


async def test_a_good_answer_is_saved_and_never_asked_for_again(connection, groq_replies):
    groq_replies.append(completion('{"price": "1800"}'))
    for _ in range(2):  # a second request would fail: only one reply is queued
        assert await ai.ask(connection, "system", "user", Price) == Price(price="1800")
    groq_replies.append(completion('{"price": "5"}'))
    assert await ai.ask(connection, "system", "another question", Price) == Price(price="5")


async def test_a_bad_answer_is_not_saved(connection, groq_replies):
    groq_replies += [completion("not json"), completion('{"price": "1800"}')]
    with pytest.raises(ai.AIError):
        await ai.ask(connection, "system", "user", Price)
    assert await ai.ask(connection, "system", "user", Price) == Price(price="1800")


# ---- Cohere ----


async def test_cohere_sorts_and_the_order_is_saved(connection, cohere_replies):
    texts = ["about something else", "the record date is in June", "no date"]
    cohere_replies.append(
        httpx.Response(200, json=fake_groq.rerank({"query": "record date", "documents": texts}))
    )
    cohere_replies.append(httpx.Response(500))  # a second request would fail
    for _ in range(2):
        assert await ai.rerank(connection, "record date", texts) == [1, 2, 0]


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (httpx.Response(401), "COHERE_API_KEY"),
        (httpx.Response(404), 'no model named "test/rerank"'),
        (httpx.Response(429), "Cohere usage limit"),
        (httpx.Response(500), "HTTP 500"),
        (httpx.ConnectError("down"), "can't be reached"),
        (httpx.Response(200, text="not json"), "expected format"),
        (httpx.Response(200, json={}), "expected format"),
        (httpx.Response(200, json={"results": [{"index": 0}]}), "expected format"),
        (httpx.Response(200, json={"results": [{"index": 1}, {"index": 1}]}), "expected format"),
    ],
)
async def test_cohere_failures_explain_themselves(connection, cohere_replies, reply, message):
    cohere_replies.append(reply)
    with pytest.raises(ai.AIError, match=message):
        await ai.rerank(connection, "query", ["one", "two"])


async def test_without_a_cohere_key_nothing_is_sent(connection, cohere_replies, monkeypatch):
    monkeypatch.setattr(ai.get_settings(), "cohere_api_key", SecretStr(""))
    cohere_replies.append(AssertionError("a request was sent"))
    with pytest.raises(ai.AIError, match="no COHERE_API_KEY"):
        await ai.rerank(connection, "query", ["one"])
