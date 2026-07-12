import pytest
from agora.config import load_config, ConfigError


VALID = """
topic: "Energia nuclear no Brasil?"
human:
  name: Iago
  persona: "Moderador humano."
limits:
  max_posts: 40
  quiescence_cycles: 3
  max_concurrent_gen: 2
agents:
  - name: Sofia
    model: llama3.1
    persona: "Cética."
    voice:
      engine: piper
      model: pt_BR-faber-medium
    triage:
      mentions: true
      llm_relevance: true
"""


def write(tmp_path, text):
    p = tmp_path / "d.yaml"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_loads_valid_config(tmp_path):
    cfg = load_config(write(tmp_path, VALID))
    assert cfg.topic.startswith("Energia")
    assert cfg.human.name == "Iago"
    assert cfg.limits.max_posts == 40
    assert len(cfg.agents) == 1
    a = cfg.agents[0]
    assert a.name == "Sofia"
    assert a.voice.engine == "piper"
    assert a.triage.mentions is True


def test_missing_topic_raises(tmp_path):
    text = VALID.replace('topic: "Energia nuclear no Brasil?"', "")
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, text))


def test_no_agents_raises(tmp_path):
    text = VALID.split("agents:")[0] + "agents: []\n"
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, text))


def test_human_persona_optional(tmp_path):
    text = VALID.replace('  persona: "Moderador humano."\n', "")
    cfg = load_config(write(tmp_path, text))
    assert cfg.human.persona is None


def test_rules_and_debate_style_parsed(tmp_path):
    text = VALID + """
rules:
  - Debata ideias, não pessoas.
  - Evite repetir argumentos já apresentados.
"""
    text = text.replace(
        "    triage:\n      mentions: true\n      llm_relevance: true\n",
        "    debate_style:\n"
        "      goals:\n"
        "        - Questionar afirmações sem evidências.\n"
        "      weaknesses:\n"
        "        - Às vezes soa arrogante.\n"
        "    triage:\n      mentions: true\n      llm_relevance: true\n",
    )
    cfg = load_config(write(tmp_path, text))
    assert cfg.rules == [
        "Debata ideias, não pessoas.",
        "Evite repetir argumentos já apresentados.",
    ]
    style = cfg.agents[0].debate_style
    assert style.goals == ["Questionar afirmações sem evidências."]
    assert style.weaknesses == ["Às vezes soa arrogante."]


def test_rules_and_debate_style_default_empty(tmp_path):
    cfg = load_config(write(tmp_path, VALID))
    assert cfg.rules == []
    assert cfg.agents[0].debate_style.goals == []
    assert cfg.agents[0].debate_style.weaknesses == []


def test_social_parsed(tmp_path):
    text = VALID + """
social:
  remember_last: 20
  avoid_repeating_self: true
  acknowledge_previous_arguments: true
  ask_questions_probability: 0.35
  change_opinion_probability: 0.10
  concede_good_points: true
"""
    cfg = load_config(write(tmp_path, text))
    s = cfg.social
    assert s.remember_last == 20
    assert s.avoid_repeating_self is True
    assert s.acknowledge_previous_arguments is True
    assert s.ask_questions_probability == 0.35
    assert s.change_opinion_probability == 0.10
    assert s.concede_good_points is True


def test_social_defaults_when_absent(tmp_path):
    cfg = load_config(write(tmp_path, VALID))
    s = cfg.social
    assert s.remember_last == 10
    assert s.avoid_repeating_self is False
    assert s.ask_questions_probability == 0.0
    assert s.change_opinion_probability == 0.0
    assert s.concede_good_points is False


def test_social_negative_remember_last_raises(tmp_path):
    text = VALID + "\nsocial:\n  remember_last: -1\n"
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, text))
