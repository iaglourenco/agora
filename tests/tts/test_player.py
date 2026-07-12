import asyncio
import pytest
from agora.tts.player import AudioPlayer


class FakeEngine:
    def __init__(self):
        self.synth_calls = []

    async def synth(self, text, voice):
        self.synth_calls.append((text, voice))
        return f"audio:{text}".encode()

    def available(self):
        return True


async def test_plays_enqueued_items_serially_in_order():
    eng = FakeEngine()
    played = []

    async def sink(audio):
        played.append(audio)

    player = AudioPlayer(eng, sink=sink)
    task = asyncio.create_task(player.run())
    await player.enqueue("um", "v1")
    await player.enqueue("dois", "v2")
    await player.stop()
    await asyncio.wait_for(task, timeout=2)
    assert played == [b"audio:um", b"audio:dois"]
    assert eng.synth_calls == [("um", "v1"), ("dois", "v2")]


async def test_muted_skips_synthesis():
    eng = FakeEngine()
    played = []

    async def sink(audio):
        played.append(audio)

    player = AudioPlayer(eng, sink=sink)
    player.toggle_mute()  # muted = True
    task = asyncio.create_task(player.run())
    await player.enqueue("um", "v1")
    await player.stop()
    await asyncio.wait_for(task, timeout=2)
    assert played == []
    assert eng.synth_calls == []


def test_toggle_mute_returns_new_state():
    player = AudioPlayer(FakeEngine())
    assert player.toggle_mute() is True
    assert player.toggle_mute() is False
