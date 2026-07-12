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


def build_session_engine(cfg, store, llm, player) -> SessionEngine:
    """Monta uma sessão nova (novo id no store, bus isolado, agentes e
    diretor frescos). `store`, `llm` e `player` são compartilhados entre
    sessões — só bus/sessão/agentes/diretor são recriados a cada chamada."""
    sid = store.create_session(cfg)
    bus = EventBus()
    session = Session(cfg, bus, store, sid, player=player)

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
              stop_names=stop_names)
        for a in cfg.agents
    ]
    director = Director(bus, llm, cfg.director.model, cfg.agents, emotion_store,
                        max_agent_streak=cfg.limits.max_agent_streak,
                        remember_last=cfg.social.remember_last)

    tasks = [asyncio.create_task(a.run()) for a in agents]
    tasks.append(asyncio.create_task(director.run()))
    tasks.append(asyncio.create_task(session.monitor()))
    return SessionEngine(bus=bus, session=session, tasks=tasks)
