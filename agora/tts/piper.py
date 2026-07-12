import asyncio
import os
import shutil


async def _default_runner(argv: list[str], stdin: bytes) -> bytes:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    out, _ = await proc.communicate(input=stdin)
    return out


class PiperEngine:
    def __init__(self, binary: str = "piper", voices_dir: str = "voices",
                 runner=None) -> None:
        self._binary = binary
        self._voices_dir = voices_dir
        self._runner = runner or _default_runner

    def available(self) -> bool:
        return shutil.which(self._binary) is not None

    async def synth(self, text: str, voice: str | None) -> bytes:
        if not text or not text.strip():
            return b""
        model_path = os.path.join(self._voices_dir, f"{voice}.onnx")
        argv = [self._binary, "-m", model_path, "-f", "-"]
        return await self._runner(argv, text.encode("utf-8"))
