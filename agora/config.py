from dataclasses import dataclass
import yaml


class ConfigError(ValueError):
    pass


@dataclass
class VoiceConfig:
    engine: str
    model: str | None


@dataclass
class TriageConfig:
    mentions: bool
    llm_relevance: bool


@dataclass
class AgentConfig:
    name: str
    model: str
    persona: str
    voice: VoiceConfig
    triage: TriageConfig


@dataclass
class HumanConfig:
    name: str
    persona: str | None


@dataclass
class Limits:
    max_posts: int
    quiescence_cycles: int
    max_concurrent_gen: int
    max_agent_streak: int = 6      # posts seguidos de agentes até esperarem o humano
    turn_delay_seconds: float = 1.0    # pausa entre falas (ritmo de conversa)
    turn_jitter_seconds: float = 0.6   # atraso aleatório: varia quem fala primeiro


@dataclass
class DiscussionConfig:
    topic: str
    human: HumanConfig
    limits: Limits
    agents: list[AgentConfig]


def _require(d: dict, key: str, ctx: str):
    if key not in d or d[key] in (None, ""):
        raise ConfigError(f"campo obrigatório ausente: {ctx}{key}")
    return d[key]


def load_config(path: str) -> DiscussionConfig:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise ConfigError("YAML raiz deve ser um mapeamento")

    topic = _require(raw, "topic", "")

    human_raw = raw.get("human") or {}
    human = HumanConfig(
        name=_require(human_raw, "name", "human."),
        persona=human_raw.get("persona"),
    )

    lim_raw = raw.get("limits") or {}
    limits = Limits(
        max_posts=int(lim_raw.get("max_posts", 60)),
        quiescence_cycles=int(lim_raw.get("quiescence_cycles", 3)),
        max_concurrent_gen=int(lim_raw.get("max_concurrent_gen", 3)),
        max_agent_streak=int(lim_raw.get("max_agent_streak", 6)),
        turn_delay_seconds=float(lim_raw.get("turn_delay_seconds", 1.0)),
        turn_jitter_seconds=float(lim_raw.get("turn_jitter_seconds", 0.6)),
    )

    agents_raw = raw.get("agents") or []
    if not isinstance(agents_raw, list) or not agents_raw:
        raise ConfigError("é necessário ao menos um agente em 'agents'")

    agents: list[AgentConfig] = []
    for i, a in enumerate(agents_raw):
        ctx = f"agents[{i}]."
        voice_raw = a.get("voice") or {}
        triage_raw = a.get("triage") or {}
        agents.append(
            AgentConfig(
                name=_require(a, "name", ctx),
                model=_require(a, "model", ctx),
                persona=_require(a, "persona", ctx),
                voice=VoiceConfig(
                    engine=voice_raw.get("engine", "piper"),
                    model=voice_raw.get("model"),
                ),
                triage=TriageConfig(
                    mentions=bool(triage_raw.get("mentions", True)),
                    llm_relevance=bool(triage_raw.get("llm_relevance", True)),
                ),
            )
        )

    return DiscussionConfig(topic=topic, human=human, limits=limits, agents=agents)
