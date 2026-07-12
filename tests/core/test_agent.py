import asyncio
from agora.core.agent import Agent, build_system_prompt
from agora.core.bus import EventBus
from agora.core.events import Post, DiscussionEnded
from agora.config import AgentConfig, VoiceConfig, TriageConfig, DebateStyle, SocialConfig


def agent_cfg(name="Sofia", debate_style=None):
    return AgentConfig(name, "llama3.1", "Você é cética.",
                       VoiceConfig("piper", "v"), TriageConfig(True, True),
                       debate_style=debate_style or DebateStyle())


class FakeLLM:
    def __init__(self, reply="resposta da Sofia", relevant=True):
        self.reply = reply
        self.relevant = relevant

    async def is_relevant(self, model, question):
        return self.relevant

    async def generate(self, model, prompt, system=None):
        return self.reply


def seq_from(start=1):
    n = {"v": start}
    def nxt():
        v = n["v"]
        n["v"] += 1
        return v
    return nxt


async def test_agent_reacts_and_publishes_post():
    bus = EventBus()
    observer = bus.subscribe()
    agent = Agent(agent_cfg(), agent_id=1, bus=bus,
                  llm=FakeLLM(), seq_counter=seq_from(10))
    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0)  # yield control to let agent task subscribe

    await bus.publish(Post(author="Iago", content="@Sofia o que acha?",
                           agent_id=None, seq=0))
    # drena eventos até achar o post da Sofia
    got = None
    for _ in range(5):
        ev = await asyncio.wait_for(observer.get(), timeout=2)
        if isinstance(ev, Post) and ev.author == "Sofia":
            got = ev
            break
    assert got is not None
    assert got.content == "resposta da Sofia"
    assert got.agent_id == 1
    assert got.seq == 10

    await bus.publish(DiscussionEnded(reason="manual"))
    await asyncio.wait_for(task, timeout=2)


async def test_agent_ignores_own_post():
    bus = EventBus()
    observer = bus.subscribe()
    agent = Agent(agent_cfg(), agent_id=1, bus=bus,
                  llm=FakeLLM(reply="resposta da Sofia"), seq_counter=seq_from())
    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0)  # yield control to let agent task subscribe

    await bus.publish(Post(author="Sofia", content="meu próprio post",
                           agent_id=1, seq=0))
    await asyncio.sleep(0.1)  # dá chance ao agente de (não) reagir
    await bus.publish(DiscussionEnded(reason="manual"))
    await asyncio.wait_for(task, timeout=2)

    # drena o observer e conta quantos Posts de "Sofia" circularam no bus.
    # deve ser exatamente 1 (o que nós mesmos publicamos) - se o agente
    # reagisse ao próprio post, haveria um segundo Post de "Sofia" aqui.
    sofia_posts = 0
    while not observer.empty():
        ev = observer.get_nowait()
        if isinstance(ev, Post) and ev.author == "Sofia":
            sofia_posts += 1
    assert sofia_posts == 1


def test_build_system_prompt_persona_only():
    cfg = agent_cfg()
    assert build_system_prompt(cfg) == "Você é cética."


def test_build_system_prompt_includes_goals_weaknesses_and_rules():
    style = DebateStyle(goals=["Pedir números."], weaknesses=["Soa arrogante."])
    cfg = agent_cfg(debate_style=style)
    prompt = build_system_prompt(cfg, rules=["Debata ideias, não pessoas."])
    assert "Você é cética." in prompt
    assert "Seus objetivos no debate:" in prompt
    assert "- Pedir números." in prompt
    assert "Seus pontos fracos" in prompt
    assert "- Soa arrogante." in prompt
    assert "Regras do debate:" in prompt
    assert "- Debata ideias, não pessoas." in prompt


async def test_agent_uses_combined_system_prompt():
    captured = {}

    class CapturingLLM:
        async def generate(self, model, prompt, system=None):
            captured["system"] = system
            return "ok"

    style = DebateStyle(goals=["Questionar afirmações."])
    cfg = agent_cfg(debate_style=style)
    bus = EventBus()
    agent = Agent(cfg, agent_id=1, bus=bus, llm=CapturingLLM(),
                 seq_counter=seq_from(), rules=["Seja educado."])
    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0)

    await bus.publish(Post(author="Iago", content="@Sofia oi",
                           agent_id=None, seq=0))
    await asyncio.sleep(0.1)
    await bus.publish(DiscussionEnded(reason="manual"))
    await asyncio.wait_for(task, timeout=2)

    assert "Você é cética." in captured["system"]
    assert "Questionar afirmações." in captured["system"]
    assert "Seja educado." in captured["system"]


def test_build_system_prompt_includes_social_behavior():
    social = SocialConfig(avoid_repeating_self=True,
                          acknowledge_previous_arguments=True,
                          concede_good_points=True)
    prompt = build_system_prompt(agent_cfg(), social=social)
    assert "Comportamento social:" in prompt
    assert "Evite repetir argumentos que você mesmo já usou antes." in prompt
    assert "Reconheça o que os outros participantes já disseram" in prompt
    assert "reconheça o ponto mesmo que você discorde" in prompt


def test_build_system_prompt_omits_social_section_by_default():
    prompt = build_system_prompt(agent_cfg())
    assert "Comportamento social:" not in prompt


async def test_agent_remembers_recent_history_in_prompt():
    captured = {}

    class CapturingLLM:
        async def generate(self, model, prompt, system=None):
            captured["prompt"] = prompt
            return "ok"

    bus = EventBus()
    social = SocialConfig(remember_last=10)
    agent = Agent(agent_cfg(), agent_id=1, bus=bus, llm=CapturingLLM(),
                 seq_counter=seq_from(), social=social)
    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0)

    await bus.publish(Post(author="Iago", content="mensagem antiga",
                           agent_id=None, seq=0))
    await asyncio.sleep(0.1)
    await bus.publish(Post(author="Iago", content="@Sofia e agora?",
                           agent_id=None, seq=1))
    await asyncio.sleep(0.1)
    await bus.publish(DiscussionEnded(reason="manual"))
    await asyncio.wait_for(task, timeout=2)

    assert "mensagem antiga" in captured["prompt"]
    assert "e agora?" in captured["prompt"]


async def test_agent_history_respects_remember_last_limit():
    captured = {}

    class CapturingLLM:
        async def generate(self, model, prompt, system=None):
            captured["prompt"] = prompt
            return "ok"

    bus = EventBus()
    social = SocialConfig(remember_last=1)  # só a última mensagem
    agent = Agent(agent_cfg(), agent_id=1, bus=bus, llm=CapturingLLM(),
                 seq_counter=seq_from(), social=social)
    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0)

    await bus.publish(Post(author="Iago", content="mensagem esquecida",
                           agent_id=None, seq=0))
    await asyncio.sleep(0.1)
    await bus.publish(Post(author="Iago", content="@Sofia e agora?",
                           agent_id=None, seq=1))
    await asyncio.sleep(0.1)
    await bus.publish(DiscussionEnded(reason="manual"))
    await asyncio.wait_for(task, timeout=2)

    assert "mensagem esquecida" not in captured["prompt"]
    assert "e agora?" in captured["prompt"]


async def test_agent_ask_questions_probability_one_always_nudges():
    captured = {}

    class CapturingLLM:
        async def generate(self, model, prompt, system=None):
            captured["prompt"] = prompt
            return "ok"

    bus = EventBus()
    social = SocialConfig(ask_questions_probability=1.0)
    agent = Agent(agent_cfg(), agent_id=1, bus=bus, llm=CapturingLLM(),
                 seq_counter=seq_from(), social=social)
    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0)

    await bus.publish(Post(author="Iago", content="@Sofia oi",
                           agent_id=None, seq=0))
    await asyncio.sleep(0.1)
    await bus.publish(DiscussionEnded(reason="manual"))
    await asyncio.wait_for(task, timeout=2)

    assert "faça uma pergunta" in captured["prompt"]


async def test_agent_change_opinion_probability_zero_never_nudges():
    captured = {}

    class CapturingLLM:
        async def generate(self, model, prompt, system=None):
            captured["prompt"] = prompt
            return "ok"

    bus = EventBus()
    social = SocialConfig(change_opinion_probability=0.0)
    agent = Agent(agent_cfg(), agent_id=1, bus=bus, llm=CapturingLLM(),
                 seq_counter=seq_from(), social=social)
    task = asyncio.create_task(agent.run())
    await asyncio.sleep(0)

    await bus.publish(Post(author="Iago", content="@Sofia oi",
                           agent_id=None, seq=0))
    await asyncio.sleep(0.1)
    await bus.publish(DiscussionEnded(reason="manual"))
    await asyncio.wait_for(task, timeout=2)

    assert "mudar de opinião" not in captured["prompt"]
