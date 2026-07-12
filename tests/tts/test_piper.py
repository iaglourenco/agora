import pytest
from agora.tts.piper import PiperEngine


async def test_synth_invokes_runner_with_model_and_text():
    captured = {}

    async def fake_runner(argv, stdin):
        captured["argv"] = argv
        captured["stdin"] = stdin
        return b"WAVDATA"

    eng = PiperEngine(binary="piper", voices_dir="voices", runner=fake_runner)
    out = await eng.synth("olá mundo", "pt_BR-faber-medium")
    assert out == b"WAVDATA"
    assert captured["stdin"] == "olá mundo".encode("utf-8")
    assert "voices/pt_BR-faber-medium.onnx" in " ".join(captured["argv"]).replace("\\", "/")
    assert captured["argv"][0] == "piper"


async def test_synth_empty_text_returns_empty_without_runner():
    called = False

    async def fake_runner(argv, stdin):
        nonlocal called
        called = True
        return b"X"

    eng = PiperEngine(runner=fake_runner)
    assert await eng.synth("   ", "v") == b""
    assert called is False


def test_available_false_when_binary_missing():
    eng = PiperEngine(binary="piper-nao-existe-xyz")
    assert eng.available() is False
