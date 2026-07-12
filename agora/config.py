from dataclasses import dataclass, field
import yaml


class ConfigError(ValueError):
    pass


@dataclass
class VoiceConfig:
    engine: str
    model: str | None


@dataclass
class TriageConfig:
    mentions: bool             # responde direto quando o humano menciona pelo nome
    director_eligible: bool    # participa do pool que o Diretor pode escolher


@dataclass
class DebateStyle:
    goals: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)


@dataclass
class AgentConfig:
    name: str
    model: str
    persona: str
    voice: VoiceConfig
    triage: TriageConfig
    debate_style: DebateStyle = field(default_factory=DebateStyle)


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
class SocialConfig:
    remember_last: int = 10            # quantos posts recentes o agente guarda de memória
    avoid_repeating_self: bool = False
    acknowledge_previous_arguments: bool = False
    concede_good_points: bool = False


@dataclass
class DirectorConfig:
    model: str = "llama3.2:3b"  # modelo que decide quem fala + beat a cada turno


@dataclass
class DiscussionConfig:
    topic: str
    human: HumanConfig
    limits: Limits
    agents: list[AgentConfig]
    rules: list[str] = field(default_factory=list)
    social: SocialConfig = field(default_factory=SocialConfig)
    director: DirectorConfig = field(default_factory=DirectorConfig)


def _require(d: dict, key: str, ctx: str):
    if key not in d or d[key] in (None, ""):
        raise ConfigError(f"campo obrigatório ausente: {ctx}{key}")
    return d[key]


def _str_list(d: dict, key: str) -> list[str]:
    value = d.get(key) or []
    if not isinstance(value, list):
        raise ConfigError(f"'{key}' deve ser uma lista de strings")
    return [str(item) for item in value]


def load_config(path: str) -> DiscussionConfig:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise ConfigError("YAML raiz deve ser um mapeamento")

    # topic é opcional: se ausente, o humano digita o assunto na hora, na TUI
    topic = str(raw.get("topic") or "")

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

    rules = _str_list(raw, "rules")

    social_raw = raw.get("social") or {}
    remember_last = int(social_raw.get("remember_last", 10))
    if remember_last < 0:
        raise ConfigError("'social.remember_last' não pode ser negativo")
    social = SocialConfig(
        remember_last=remember_last,
        avoid_repeating_self=bool(social_raw.get("avoid_repeating_self", False)),
        acknowledge_previous_arguments=bool(
            social_raw.get("acknowledge_previous_arguments", False)),
        concede_good_points=bool(social_raw.get("concede_good_points", False)),
    )

    director_raw = raw.get("director") or {}
    director = DirectorConfig(model=director_raw.get("model", "llama3.2:3b"))

    agents_raw = raw.get("agents") or []
    if not isinstance(agents_raw, list) or not agents_raw:
        raise ConfigError("é necessário ao menos um agente em 'agents'")

    agents: list[AgentConfig] = []
    for i, a in enumerate(agents_raw):
        ctx = f"agents[{i}]."
        voice_raw = a.get("voice") or {}
        triage_raw = a.get("triage") or {}
        style_raw = a.get("debate_style") or {}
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
                    director_eligible=bool(
                        triage_raw.get("director_eligible",
                                      triage_raw.get("llm_relevance", True))),
                ),
                debate_style=DebateStyle(
                    goals=_str_list(style_raw, "goals"),
                    weaknesses=_str_list(style_raw, "weaknesses"),
                ),
            )
        )

    return DiscussionConfig(topic=topic, human=human, limits=limits,
                            agents=agents, rules=rules, social=social,
                            director=director)
