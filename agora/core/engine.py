import asyncio
from dataclasses import dataclass, field

from agora.core.bus import EventBus
from agora.core.session import Session
from agora.core.agent import Agent
from agora.core.director import Director
from agora.core.emotion import EmotionStore


@dataclass
class SessionEngine:
    """Um conjunto de componentes de uma sessão de discussão: bus, sessão e
    as tasks (agentes, diretor, monitor) que a mantêm rodando."""
    bus: EventBus
    session: Session
    tasks: list[asyncio.Task] = field(default_factory=list)


def build_session_engine(cfg, store, llm, sid=None, seed_posts=None,
                         config_path=None) -> SessionEngine:
    """Monta uma sessão (bus isolado, agentes e diretor frescos). `store` e
    `llm` são compartilhados entre sessões — só bus/sessão/agentes/diretor
    são recriados a cada chamada.

    `sid`/`seed_posts`: retomar uma sessão existente em vez de criar uma
    nova — `sid` é o id já gravado no store e `seed_posts` o histórico
    (`store.load_posts(sid)`) usado pra pré-popular a memória de agentes e
    diretor, e continuar a numeração de `seq` de onde parou.
    `config_path`: caminho do YAML usado, gravado numa sessão nova pra dar
    pra retomar depois sem informar o config de novo."""
    seed_posts = seed_posts or []
    if sid is None:
        sid = store.create_session(cfg, config_path)
    else:
        store.resume_session(sid)
    bus = EventBus()
    session = Session(cfg, bus, store, sid)
    if seed_posts:
        session.seed_seq(seed_posts[-1].seq)

    speaking_lock = asyncio.Lock()  # compartilhado: um agente fala por vez
    emotion_store = EmotionStore()
    stop_names = [a.name for a in cfg.agents] + [cfg.human.name]
    agents = [
        Agent(a, store.agent_id_for(a.name), bus, llm, session.next_seq,
              speaking_lock=speaking_lock,
              turn_delay=cfg.limits.turn_delay_seconds,
              turn_jitter=cfg.limits.turn_jitter_seconds,
              rules=cfg.rules,
              social=cfg.social,
              emotion_store=emotion_store,
              stop_names=stop_names,
              seed_history=seed_posts,
              initial_notes=store.load_persona_notes(a.name),
              save_notes=store.save_persona_notes)
        for a in cfg.agents
    ]
    director = Director(bus, llm, cfg.director.model, cfg.agents, emotion_store,
                        max_agent_streak=cfg.limits.max_agent_streak,
                        remember_last=cfg.social.remember_last,
                        autonomous_interval=cfg.limits.autonomous_interval_seconds,
                        seed_history=seed_posts)

    tasks = [asyncio.create_task(a.run()) for a in agents]
    tasks.append(asyncio.create_task(director.run()))
    tasks.append(asyncio.create_task(session.monitor()))
    return SessionEngine(bus=bus, session=session, tasks=tasks)
