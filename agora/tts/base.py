from typing import Protocol, runtime_checkable


@runtime_checkable
class TTSEngine(Protocol):
    async def synth(self, text: str, voice: str | None) -> bytes: ...
    def available(self) -> bool: ...


class NullEngine:
    async def synth(self, text: str, voice: str | None) -> bytes:
        return b""

    def available(self) -> bool:
        return False
