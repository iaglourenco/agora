from agora.tts.base import NullEngine


async def test_null_engine_synth_returns_empty():
    eng = NullEngine()
    assert await eng.synth("olá", "qualquer") == b""


def test_null_engine_not_available():
    assert NullEngine().available() is False
