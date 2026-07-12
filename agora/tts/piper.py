import asyncio
import importlib.util
import os
import sys
import tempfile


async def _default_runner(argv: list[str]) -> int:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.wait()
    return proc.returncode or 0


class PiperEngine:
    """TTS via piper1-gpl (pacote `piper-tts`).

    Invoca `python -m piper -m <voz>.onnx -f <wav> -- <texto>`, escreve o WAV
    em arquivo temporário e devolve os bytes. `voice` é o nome do arquivo de
    voz (sem extensão) dentro de `voices_dir` (ex.: "pt_BR-faber-medium").
    """

    def __init__(self, voices_dir: str = "voices", python_exe: str | None = None,
                 runner=None) -> None:
        self._voices_dir = voices_dir
        self._python = python_exe or sys.executable
        self._runner = runner or _default_runner

    def available(self) -> bool:
        return (importlib.util.find_spec("piper") is not None
                and os.path.isdir(self._voices_dir))

    async def synth(self, text: str, voice: str | None) -> bytes:
        if not text or not text.strip():
            return b""
        model_path = os.path.join(self._voices_dir, f"{voice}.onnx")
        if not os.path.isfile(model_path):
            return b""
        fd, tmp = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            argv = [self._python, "-m", "piper", "-m", model_path,
                    "-f", tmp, "--", text]
            rc = await self._runner(argv)
            if rc != 0:
                return b""
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
