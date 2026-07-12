import asyncio
from agora.core.events import Post, DiscussionEnded, AgentThinking


class Session:
    def __init__(self, cfg, bus, store, session_id: int, player=None) -> None:
        self._cfg = cfg
        self._bus = bus
        self._store = store
        self._sid = session_id
        self._player = player
        self._seq = 0
        self._ended = False
        self.poll_interval = 1.0

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    async def post_human(self, text: str) -> None:
        await self._bus.publish(
            Post(author=self._cfg.human.name, content=text,
                 agent_id=None, seq=self.next_seq()))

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
                    if self._player is not None and ev.agent_id is not None:
                        voice = self._voice_for(ev.author)
                        await self._player.enqueue(ev.content, voice)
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

    def _voice_for(self, author: str) -> str | None:
        for a in self._cfg.agents:
            if a.name == author:
                return a.voice.model
        return None
