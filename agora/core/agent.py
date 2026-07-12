from agora.core.bus import EventBus
from agora.core.events import Post, DiscussionEnded, ErrorEvent, AgentThinking
from agora.core.triage import should_react


class Agent:
    def __init__(self, cfg, agent_id: int, bus: EventBus, llm, seq_counter,
                 max_agent_streak: int = 6) -> None:
        self._cfg = cfg
        self._id = agent_id
        self._bus = bus
        self._llm = llm
        self._next_seq = seq_counter
        self._max_streak = max_agent_streak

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
                    streak = 0          # humano falou: zera
                else:
                    streak += 1         # mais um post de agente (inclui o próprio)
                if ev.author == self._cfg.name:
                    continue            # não reage ao próprio post
                if not should_react(self._cfg.name, self._cfg.triage, ev,
                                    streak, self._max_streak):
                    continue
                await self._bus.publish(AgentThinking(self._cfg.name, True))
                try:
                    prompt = (
                        f"Você participa de uma discussão sobre um tema. "
                        f"Mensagem de {ev.author}: \"{ev.content}\". "
                        f"Responda de forma breve e em primeira pessoa."
                    )
                    text = await self._llm.generate(
                        self._cfg.model, prompt, system=self._cfg.persona)
                    await self._bus.publish(
                        Post(author=self._cfg.name, content=text.strip(),
                             agent_id=self._id, seq=self._next_seq(),
                             in_reply_to=ev.seq))
                except Exception as e:
                    await self._bus.publish(
                        ErrorEvent(source=f"gen:{self._cfg.name}", message=str(e)))
                finally:
                    await self._bus.publish(AgentThinking(self._cfg.name, False))
        finally:
            self._bus.unsubscribe(q)
