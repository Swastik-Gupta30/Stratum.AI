import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from caace import ai


class Price(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price: str


def completion(content: str | None) -> httpx.Response:
    message = {"role": "assistant", "content": content}
    return httpx.Response(
        200,
        json={
            "id": "1",
            "object": "chat.completion",
            "created": 0,
            "model": "test/model",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        },
    )


async def test_returns_the_validated_answer(groq_replies):
    groq_replies.append(completion('{"price": "1800"}'))
    assert await ai.ask("system", "user", Price) == Price(price="1800")


@pytest.mark.parametrize(
    "content", [None, "", "not json", "0", "{}", '{"price": null}', '{"price": "1", "extra": 1}']
)
async def test_an_unusable_answer_is_an_error_not_a_value(groq_replies, content):
    groq_replies.append(completion(content))
    with pytest.raises(ai.AIError, match="expected format"):
        await ai.ask("system", "user", Price)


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
async def test_provider_failures_explain_themselves(groq_replies, reply, message):
    groq_replies.append(reply)
    with pytest.raises(ai.AIError, match=message):
        await ai.ask("system", "user", Price)
