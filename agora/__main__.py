import argparse
import asyncio
import sys

from agora.config import load_config
from agora.store.sqlite import SqliteStore
from agora.llm.ollama_client import OllamaClient
from agora.core.bus import EventBus
from agora.core.session import Session
from agora.core.agent import Agent
from agora.core.director import Director
from agora.core.emotion import EmotionStore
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
    sid = store.create_session(cfg)

    bus = EventBus()
    llm = OllamaClient()

    if not await llm.health():
        print("ERRO: ollama indisponível em http://localhost:11434", file=sys.stderr)
        await llm.aclose()
        return

    engine, player = build_tts(cfg)
    session = Session(cfg, bus, store, sid, player=player)

    speaking_lock = asyncio.Lock()  # compartilhado: um agente fala por vez
    emotion_store = EmotionStore()
    agents = [
        Agent(a, store.agent_id_for(a.name), bus, llm, session.next_seq,
              speaking_lock=speaking_lock,
              turn_delay=cfg.limits.turn_delay_seconds,
              turn_jitter=cfg.limits.turn_jitter_seconds,
              rules=cfg.rules,
              social=cfg.social,
              emotion_store=emotion_store)
        for a in cfg.agents
    ]
    director = Director(bus, llm, cfg.director.model, cfg.agents, emotion_store,
                        max_agent_streak=cfg.limits.max_agent_streak,
                        remember_last=cfg.social.remember_last)

    tasks = [asyncio.create_task(a.run()) for a in agents]
    tasks.append(asyncio.create_task(director.run()))
    tasks.append(asyncio.create_task(session.monitor()))
    # Sem watch_quiescence na TUI: há um humano presente; ele encerra (Ctrl+C).
    # Quiescence/teto são para execução autônoma/headless.
    tasks.append(asyncio.create_task(player.run()))

    app = AgoraApp(cfg, bus, session, player=player)
    # o tópico inicial é postado pela própria TUI em on_mount (após assinar o bus)
    try:
        await app.run_async()
    finally:
        await session.end("manual")
        await player.stop()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await llm.aclose()


def main() -> None:
    ns = parse_args(sys.argv[1:])
    if ns.command == "run":
        asyncio.run(run_discussion(ns.config, ns.db))


if __name__ == "__main__":
    main()
