import asyncio
import random
from agora.core.bus import EventBus
from agora.core.events import Post, DiscussionEnded, ErrorEvent, AgentThinking
from agora.core.triage import should_react


def build_system_prompt(cfg, rules=()) -> str:
    """Combina persona + debate_style (do AgentConfig) + regras globais do
    debate num único system prompt."""
    parts = [cfg.persona]

    style = cfg.debate_style
    if style.goals:
        goals = "\n".join(f"- {g}" for g in style.goals)
        parts.append(f"Seus objetivos no debate:\n{goals}")
    if style.weaknesses:
        weaknesses = "\n".join(f"- {w}" for w in style.weaknesses)
        parts.append(
            f"Seus pontos fracos (podem aparecer na sua fala):\n{weaknesses}"
        )

    if rules:
        rules_text = "\n".join(f"- {r}" for r in rules)
        parts.append(f"Regras do debate:\n{rules_text}")

    return "\n\n".join(parts)


class Agent:
    def __init__(
        self,
        cfg,
        agent_id: int,
        bus: EventBus,
        llm,
        seq_counter,
        max_agent_streak: int = 6,
        speaking_lock=None,
        turn_delay: float = 0.0,
        turn_jitter: float = 0.0,
        all_agent_names=(),
        rules=(),
    ) -> None:
        self._cfg = cfg
        self._id = agent_id
        self._bus = bus
        self._llm = llm
        self._next_seq = seq_counter
        self._max_streak = max_agent_streak
        # trava compartilhada: só um agente fala por vez (sensação de conversa)
        self._lock = speaking_lock or asyncio.Lock()
        self._turn_delay = turn_delay
        self._turn_jitter = turn_jitter
        self._all_names = tuple(all_agent_names)
        self._system = build_system_prompt(cfg, rules)

    async def run(self) -> None:
        q = self._bus.subscribe()
        # posts seguidos de agentes desde a última fala do humano
        streak = 0
        try:
            while True:
                ev = await q.get()
                if isinstance(ev, DiscussionEnded):
                    break
                if not isinstance(ev, Post):
                    continue
                # atualiza a rajada com base na autoria deste post
                if ev.agent_id is None:
                    streak = 0  # humano falou: zera
                else:
                    streak += 1  # mais um post de agente (inclui o próprio)
                if ev.author == self._cfg.name:
                    continue  # não reage ao próprio post
                if not should_react(
                    self._cfg.name,
                    self._cfg.triage,
                    ev,
                    streak,
                    self._max_streak,
                    self._all_names,
                ):
                    continue
                await self._speak(ev)
        finally:
            self._bus.unsubscribe(q)

    async def _speak(self, ev: Post) -> None:
        # atraso aleatório: quem fala primeiro varia (não é sempre a mesma ordem)
        if self._turn_jitter:
            await asyncio.sleep(random.uniform(0, self._turn_jitter))
        # só um agente por vez: espera quem estiver falando terminar
        async with self._lock:
            await self._bus.publish(AgentThinking(self._cfg.name, True))
            try:
                prompt = (
                    f"Você está num grupo de conversa com outros agentes e um humano. "
                    f'Mensagem de {ev.author}: "{ev.content}". '
                    f"Responda de forma breve e em primeira pessoa."
                )
                text = await self._llm.generate(
                    self._cfg.model, prompt, system=self._system
                )
                await self._bus.publish(
                    Post(
                        author=self._cfg.name,
                        content=text.strip(),
                        agent_id=self._id,
                        seq=self._next_seq(),
                        in_reply_to=ev.seq,
                    )
                )
            except Exception as e:
                await self._bus.publish(
                    ErrorEvent(source=f"gen:{self._cfg.name}", message=str(e))
                )
            finally:
                await self._bus.publish(AgentThinking(self._cfg.name, False))
            if self._turn_delay:
                await asyncio.sleep(self._turn_delay)  # pausa entre falas
