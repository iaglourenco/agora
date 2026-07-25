import argparse
import asyncio
import sys

import httpx

from agora.config import load_config
from agora.store.sqlite import SqliteStore
from agora.llm.ollama_client import OllamaClient
from agora.core.engine import build_session_engine
from agora.tui.app import AgoraApp


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="agora")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="rodar uma discussão")
    run.add_argument(
        "config", nargs="?", default=None,
        help="caminho do YAML de discussão (opcional com --resume, se a "
             "sessão já tiver um YAML salvo)")
    run.add_argument("--db", default="agora.db", help="caminho do SQLite")
    run.add_argument(
        "--resume", nargs="?", const=-1, type=int, default=None, metavar="ID",
        help="retoma uma sessão do --db em vez de criar uma nova "
             "(a última, se omitir o id)")
    return parser.parse_args(argv)


async def ensure_models(llm: OllamaClient, cfg) -> bool:
    """Confere se todo modelo citado no YAML já existe local; baixa o que
    faltar (`ollama pull`) antes de começar a sessão."""
    needed = {cfg.director.model} | {a.model for a in cfg.agents}
    have = await llm.list_models()
    missing = sorted(needed - have)
    for model in missing:
        print(f"modelo '{model}' não encontrado local, baixando (ollama pull)...")

        def report(status: str, model=model) -> None:
            print(f"\r  {model}: {status}", end="", flush=True)

        try:
            await llm.pull(model, on_progress=report)
        except (httpx.HTTPError, RuntimeError) as e:
            print(f"\nERRO: falha ao baixar '{model}': {e}", file=sys.stderr)
            return False
        print()  # fecha a linha de progresso
    return True


def _resolve_resume(store: SqliteStore, resume: int) -> int | None:
    """`resume == -1` (flag sem valor) -> última sessão do --db; senão o id
    pedido. Imprime as sessões disponíveis se o alvo não existir."""
    sid = store.latest_session_id() if resume == -1 else resume
    if sid is not None and store.session_exists(sid):
        return sid
    if sid is None:
        print("ERRO: nenhuma sessão encontrada nesse --db.", file=sys.stderr)
    else:
        print(f"ERRO: sessão {sid} não encontrada nesse --db.", file=sys.stderr)
    rows = store.list_sessions()
    if rows:
        print("Sessões disponíveis:", file=sys.stderr)
        for r in rows:
            preview = r["preview"] or "(sem mensagens ainda)"
            print(f"  {r['id']}: {preview[:60]!r} ({r['status']}, {r['created_at']})",
                  file=sys.stderr)
    return None


async def run_discussion(config_path: str | None, db_path: str = "agora.db",
                         resume: int | None = None) -> None:
    store = SqliteStore(db_path)
    store.init_schema()

    sid, seed_posts = None, []
    if resume is not None:
        sid = _resolve_resume(store, resume)
        if sid is None:
            return
        if config_path is None:
            config_path = store.config_path_for(sid)
            if config_path is None:
                print(f"ERRO: sessão {sid} não tem YAML salvo (banco antigo) — "
                      "informe o caminho do config explicitamente.", file=sys.stderr)
                return
        seed_posts = store.load_posts(sid)

    if config_path is None:
        print("ERRO: informe o caminho do YAML (ou use --resume numa "
              "sessão que já tenha um salvo).", file=sys.stderr)
        return

    cfg = load_config(config_path)

    llm = OllamaClient()
    if not await llm.health():
        print("ERRO: ollama indisponível em http://localhost:11434", file=sys.stderr)
        await llm.aclose()
        return

    if not await ensure_models(llm, cfg):
        await llm.aclose()
        return

    # engine/llm/store são persistentes: sobrevivem a "nova sessão" (Ctrl+N),
    # só bus/sessão/agentes/diretor são recriados a cada chamada. Retomar só
    # se aplica à primeira sessão do processo — "nova sessão" depois disso
    # sempre começa do zero.
    def build_engine():
        return build_session_engine(cfg, store, llm, config_path=config_path)

    initial_engine = build_session_engine(
        cfg, store, llm, sid=sid, seed_posts=seed_posts, config_path=config_path)
    app = AgoraApp(cfg, initial_engine, build_engine, llm, resume_posts=seed_posts)
    try:
        await app.run_async()
    finally:
        await llm.aclose()


def main() -> None:
    ns = parse_args(sys.argv[1:])
    if ns.command == "run":
        asyncio.run(run_discussion(ns.config, ns.db, ns.resume))


if __name__ == "__main__":
    main()
