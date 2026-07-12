from agora.tts.piper import PiperEngine


async def test_synth_writes_wav_and_returns_bytes(tmp_path):
    voices = tmp_path / "voices"
    voices.mkdir()
    (voices / "pt_BR-faber-medium.onnx").write_bytes(b"fake-model")
    captured = {}

    async def fake_runner(argv):
        captured["argv"] = argv
        out = argv[argv.index("-f") + 1]
        with open(out, "wb") as f:
            f.write(b"RIFFDATA")
        return 0

    eng = PiperEngine(voices_dir=str(voices), runner=fake_runner)
    out = await eng.synth("olá mundo", "pt_BR-faber-medium")
    assert out == b"RIFFDATA"
    argv = captured["argv"]
    assert "piper" in argv
    assert argv[argv.index("--") + 1] == "olá mundo"
    assert any(a.endswith("pt_BR-faber-medium.onnx") for a in argv)


async def test_synth_empty_text_returns_empty_without_runner():
    called = False

    async def fake_runner(argv):
        nonlocal called
        called = True
        return 0

    eng = PiperEngine(runner=fake_runner)
    assert await eng.synth("   ", "v") == b""
    assert called is False


async def test_synth_missing_voice_returns_empty(tmp_path):
    voices = tmp_path / "voices"
    voices.mkdir()
    called = False

    async def fake_runner(argv):
        nonlocal called
        called = True
        return 0

    eng = PiperEngine(voices_dir=str(voices), runner=fake_runner)
    assert await eng.synth("oi", "inexistente") == b""
    assert called is False


async def test_synth_returns_empty_on_nonzero_exit(tmp_path):
    voices = tmp_path / "voices"
    voices.mkdir()
    (voices / "v.onnx").write_bytes(b"m")

    async def fake_runner(argv):
        return 1

    eng = PiperEngine(voices_dir=str(voices), runner=fake_runner)
    assert await eng.synth("oi", "v") == b""


def test_available_false_when_voices_dir_missing(tmp_path):
    eng = PiperEngine(voices_dir=str(tmp_path / "nao-existe"))
    assert eng.available() is False
