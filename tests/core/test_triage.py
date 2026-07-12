import pytest
from agora.core.triage import is_mentioned, should_react
from agora.config import TriageConfig
from agora.core.events import Post


def post(text):
    return Post(author="X", content=text, agent_id=None, seq=0)


class FakeLLM:
    def __init__(self, relevant):
        self.relevant = relevant
        self.calls = 0

    async def is_relevant(self, model, question):
        self.calls += 1
        return self.relevant


def test_is_mentioned_by_at():
    assert is_mentioned("Sofia", "concordo com @Sofia nisso")


def test_is_mentioned_by_word():
    assert is_mentioned("Sofia", "a Sofia tem razão")


def test_not_mentioned_substring():
    assert not is_mentioned("Ana", "banana é fruta")


async def test_should_react_true_when_mentioned_without_llm():
    llm = FakeLLM(relevant=False)
    tri = TriageConfig(mentions=True, llm_relevance=True)
    assert await should_react("Sofia", "m", tri, post("oi @Sofia"), llm) is True
    assert llm.calls == 0  # não gasta LLM se já foi mencionado


async def test_should_react_uses_llm_when_not_mentioned():
    llm = FakeLLM(relevant=True)
    tri = TriageConfig(mentions=True, llm_relevance=True)
    assert await should_react("Sofia", "m", tri, post("assunto qualquer"), llm) is True
    assert llm.calls == 1


async def test_should_not_react_when_llm_disabled_and_not_mentioned():
    llm = FakeLLM(relevant=True)
    tri = TriageConfig(mentions=True, llm_relevance=False)
    assert await should_react("Sofia", "m", tri, post("nada a ver"), llm) is False
    assert llm.calls == 0
