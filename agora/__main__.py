import argparse
import asyncio
import sys

from agora.config import load_config
from agora.store.sqlite import SqliteStore
from agora.llm.ollama_client import OllamaClient
from agora.core.engine import build_session_engine
from agora.tts.base import NullEngine
from agora.tts.piper import PiperEngine
from agora.tts.player import AudioPlayer
from agora.tui.app import AgoraApp


def _wav_sink():
    """Toca bytes WAV. Usa winsound (Windows, stdlib). None em outros SOs."""
    try:
        import winsound
    except ImportError:
        return None

    async def sink(audio: bytes) -> None:
        if not audio:
            return
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(
                None, lambda: winsound.PlaySound(audio, winsound.SND_MEMORY))
        except RuntimeError:
            pass  # sem dispositivo de áudio: degrada em silêncio

    return sink


def build_tts(cfg):
    piper = PiperEngine()
    engine = piper if piper.available() else NullEngine()
    player = AudioPlayer(engine, sink=_wav_sink())
    return engine, player


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="agora")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="rodar uma discussão")
    run.add_argument("config", help="caminho do YAML de discussão")
    run.add_argument("--db", default="agora.db", help="caminho do SQLite")
    return parser.parse_args(argv)


async def run_discussion(config_path: str, db_path: str = "agora.db") -> None:
    cfg = load_config(config_path)

    store = SqliteStore(db_path)
    store.init_schema()

    llm = OllamaClient()
    if not await llm.health():
        print("ERRO: ollama indisponível em http://localhost:11434", file=sys.stderr)
        await llm.aclose()
        return

    # engine/player/llm/store são persistentes: sobrevivem a "nova sessão"
    # (Ctrl+N), só bus/sessão/agentes/diretor são recriados a cada chamada
    tts_engine, player = build_tts(cfg)
    player_task = asyncio.create_task(player.run())

    def build_engine():
        return build_session_engine(cfg, store, llm, player)

    initial_engine = build_engine()
    app = AgoraApp(cfg, initial_engine, build_engine, player=player)
    try:
        await app.run_async()
    finally:
        await player.stop()
        player_task.cancel()
        await asyncio.gather(player_task, return_exceptions=True)
        await llm.aclose()


def main() -> None:
    ns = parse_args(sys.argv[1:])
    if ns.command == "run":
        asyncio.run(run_discussion(ns.config, ns.db))


if __name__ == "__main__":
    main()
