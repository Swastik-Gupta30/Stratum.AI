"""
LLM module — provides chat completion via Groq.
"""
from src.llm.groq_llm import chat_completion, get_groq_llm

__all__ = ["chat_completion", "get_groq_llm"]
