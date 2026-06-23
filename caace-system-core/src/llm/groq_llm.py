"""
Groq LLM wrapper for the CAACE system.

Provides two interfaces:
  1. chat_completion() — a simple function for one-off LLM calls.
  2. get_groq_llm()    — returns a LangChain ChatGroq instance for use in
                         LangGraph agents and chains.

Both read GROQ_API_KEY from the central Settings object.
"""

import logging
from typing import List, Dict, Any, Optional

from groq import Groq
from langchain_groq import ChatGroq

from src.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Default model — Groq-hosted Llama 3 70B (fast inference)
# Change this or pass `model=` at call sites to use a different model.
# ---------------------------------------------------------------------------
DEFAULT_MODEL = "llama-3.3-70b-versatile"


def _get_client() -> Groq:
    """Return a configured Groq SDK client, validated at first use."""
    if not settings.GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is not set. "
            "Add a valid key to caace-system-core/.env and restart the containers."
        )
    return Groq(api_key=settings.GROQ_API_KEY)


# ---------------------------------------------------------------------------
# 1. Simple function interface (direct SDK call)
# ---------------------------------------------------------------------------
def chat_completion(
    messages: List[Dict[str, str]],
    *,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.7,
    max_tokens: int = 1024,
    **extra_kwargs: Any,
) -> str:
    """
    Send a chat-completion request to Groq and return the generated text.

    Parameters
    ----------
    messages : list of {"role": ..., "content": ...}
    model : Groq-hosted model name (default: llama-3.3-70b-versatile)
    temperature : sampling temperature
    max_tokens : max tokens to generate
    **extra_kwargs : forwarded to Groq API

    Returns
    -------
    str — the assistant's reply text.
    """
    client = _get_client()

    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **extra_kwargs,
        )
        return response.choices[0].message.content
    except Exception as e:
        logger.error(f"Groq chat completion failed: {e}")
        raise


# ---------------------------------------------------------------------------
# 2. LangChain-compatible interface (for LangGraph / chains)
# ---------------------------------------------------------------------------
def get_groq_llm(
    model: str = DEFAULT_MODEL,
    temperature: float = 0.7,
    max_tokens: Optional[int] = 1024,
) -> ChatGroq:
    """
    Return a LangChain ChatGroq instance ready for use in agents / chains.

    Usage
    -----
        from src.llm import get_groq_llm
        llm = get_groq_llm()
        response = llm.invoke("Hello!")
    """
    if not settings.GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is not set. "
            "Add a valid key to caace-system-core/.env and restart the containers."
        )

    return ChatGroq(
        groq_api_key=settings.GROQ_API_KEY,
        model_name=model,
        temperature=temperature,
        max_tokens=max_tokens,
    )
