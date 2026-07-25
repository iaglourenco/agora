import asyncio
from agora.core.events import Post, DiscussionEnded, AgentThinking


class Session:
    def __init__(self, cfg, bus, store, session_id: int) -> None:
        self._cfg = cfg
        self._bus = bus
        self._store = store
        self._sid = session_id
        self._seq = 0
        self._ended = False
        self.poll_interval = 1.0

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def seed_seq(self, last_seq: int) -> None:
        """Ao retomar sessão: continua a numeração depois do último post já
        gravado, em vez de recomeçar em 1."""
        self._seq = last_seq

    async def post_human(self, text: str, in_reply_to: int | None = None) -> None:
        await self._bus.publish(
            Post(author=self._cfg.human.name, content=text,
                 agent_id=None, seq=self.next_seq(), in_reply_to=in_reply_to))

    async def end(self, reason: str) -> None:
        if self._ended:
            return
        self._ended = True
        await self._bus.publish(DiscussionEnded(reason=reason))
        self._store.end_session(self._sid, reason)

    async def monitor(self) -> None:
        q = self._bus.subscribe()
        post_count = 0
        try:
            while True:
                ev = await q.get()
                self._store.record(self._sid, ev)
                if isinstance(ev, DiscussionEnded):
                    break
                if isinstance(ev, Post):
                    post_count += 1
                    if post_count >= self._cfg.limits.max_posts:
                        await self.end("max_posts")
        finally:
            self._bus.unsubscribe(q)

    async def watch_quiescence(self) -> None:
        q = self._bus.subscribe()
        idle = 0
        inflight = 0
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=self.poll_interval)
                except asyncio.TimeoutError:
                    # só conta ocioso quando ninguém está gerando resposta
                    if inflight > 0:
                        continue
                    idle += 1
                    if idle >= self._cfg.limits.quiescence_cycles:
                        await self.end("quiescence")
                        break
                    continue
                if isinstance(ev, DiscussionEnded):
                    break
                if isinstance(ev, AgentThinking):
                    inflight = max(0, inflight + (1 if ev.active else -1))
                    idle = 0
                elif isinstance(ev, Post):
                    idle = 0
        finally:
            self._bus.unsubscribe(q)
