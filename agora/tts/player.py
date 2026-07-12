import asyncio


async def _noop_sink(audio: bytes) -> None:
    return None


class AudioPlayer:
    _SENTINEL = None

    def __init__(self, engine, sink=None, muted: bool = False) -> None:
        self._engine = engine
        self._sink = sink or _noop_sink
        self._queue: asyncio.Queue = asyncio.Queue()
        self.muted = muted

    async def enqueue(self, text: str, voice: str | None) -> None:
        await self._queue.put((text, voice))

    async def stop(self) -> None:
        await self._queue.put(self._SENTINEL)

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        return self.muted

    def skip(self) -> None:
        # sem preempção do subprocess atual no MVP; skip afeta o próximo item
        pass

    async def run(self) -> None:
        while True:
            item = await self._queue.get()
            if item is self._SENTINEL:
                break
            text, voice = item
            if self.muted:
                continue
            audio = await self._engine.synth(text, voice)
            if audio:
                await self._sink(audio)
