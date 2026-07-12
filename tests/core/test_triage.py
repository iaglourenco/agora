from agora.core.triage import is_mentioned, should_react
from agora.config import TriageConfig
from agora.core.events import Post


def human_post(text):
    return Post(author="Iago", content=text, agent_id=None, seq=0)


def agent_post(text, name="Caio"):
    return Post(author=name, content=text, agent_id=2, seq=0)


def test_is_mentioned_by_at():
    assert is_mentioned("Sofia", "concordo com @Sofia nisso")


def test_is_mentioned_by_word():
    assert is_mentioned("Sofia", "a Sofia tem razão")


def test_not_mentioned_substring():
    assert not is_mentioned("Ana", "banana é fruta")


def test_reacts_when_mentioned():
    tri = TriageConfig(mentions=True, llm_relevance=False)
    assert should_react("Sofia", tri, human_post("oi @Sofia"), 0, 6) is True


def test_reacts_to_human_message_without_mention():
    tri = TriageConfig(mentions=True, llm_relevance=True)
    assert should_react("Sofia", tri, human_post("assunto qualquer"), 99, 6) is True


def test_reacts_to_peer_within_streak():
    tri = TriageConfig(mentions=True, llm_relevance=True)
    assert should_react("Sofia", tri, agent_post("opinião do colega"), 3, 6) is True


def test_stops_reacting_to_peer_beyond_streak():
    tri = TriageConfig(mentions=True, llm_relevance=True)
    assert should_react("Sofia", tri, agent_post("mais uma"), 6, 6) is False


def test_peer_mention_does_not_bypass_streak():
    # menção de outro agente NÃO fura o teto (evita loop citando nomes)
    tri = TriageConfig(mentions=True, llm_relevance=True)
    assert should_react("Sofia", tri, agent_post("e a @Sofia?"), 6, 6) is False


def test_human_mention_always_reacts_even_in_mention_only():
    tri = TriageConfig(mentions=True, llm_relevance=False)
    assert should_react("Sofia", tri, human_post("oi @Sofia"), 99, 6) is True


def test_mention_only_ignores_non_mention():
    tri = TriageConfig(mentions=True, llm_relevance=False)
    assert should_react("Sofia", tri, human_post("nada a ver"), 0, 6) is False


NAMES = ("Sofia", "Caio", "Anésio")


def test_directed_message_only_mentioned_reacts():
    tri = TriageConfig(mentions=True, llm_relevance=True)
    p = human_post("@Caio o que você acha?")
    assert should_react("Caio", tri, p, 0, 6, NAMES) is True
    assert should_react("Sofia", tri, p, 0, 6, NAMES) is False
    assert should_react("Anésio", tri, p, 0, 6, NAMES) is False


def test_undirected_human_message_all_react():
    tri = TriageConfig(mentions=True, llm_relevance=True)
    p = human_post("e aí, o que acham disso tudo?")
    assert should_react("Sofia", tri, p, 0, 6, NAMES) is True
    assert should_react("Caio", tri, p, 0, 6, NAMES) is True
