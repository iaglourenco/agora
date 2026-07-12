import asyncio
from datetime import datetime
from textual.app import App, ComposeResult
from textual.widgets import Header, Footer, Input, RichLog
from agora.core.events import Post, DiscussionEnded, ErrorEvent, AgentThinking
from agora.tui.widgets import (
    format_post, format_thinking, format_error, format_ended, format_notice,
)


class AgoraApp(App):
    CSS = "RichLog { height: 1fr; } Input { dock: bottom; }"
    BINDINGS = [
        ("ctrl+c", "quit_discussion", "Sair"),
        ("ctrl+n", "new_session", "Nova sessão"),
        ("ctrl+m", "toggle_mute", "Mute"),
        ("ctrl+s", "skip_audio", "Skip"),
        ("ctrl+e", "export_transcript", "Exportar"),
    ]

    def __init__(self, cfg, engine, build_engine, player=None) -> None:
        super().__init__()
        self._cfg = cfg
        self._initial_engine = engine
        self._build_engine = build_engine
        self._player = player
        self._bus = None
        self._session = None
        self._engine_tasks: list = []
        self._consumer = None
        self._posts: list[Post] = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield RichLog(id="thread", wrap=True, markup=False)
        yield Input(placeholder=f"{self._cfg.human.name}, escreva aqui…", id="human")
        yield Footer()

    def _attach_engine(self, engine) -> None:
        self._bus = engine.bus
        self._session = engine.session
        self._engine_tasks = engine.tasks
        # assina o bus ANTES de qualquer publish, senão o tópico some do log
        self._queue = self._bus.subscribe()
        self._consumer = asyncio.create_task(self.consume_bus())

    async def on_mount(self) -> None:
        self.title = "Ágora"
        self.sub_title = self._cfg.topic or "(digite o assunto na primeira mensagem)"
        self._attach_engine(self._initial_engine)
        # se o YAML define um tópico fixo, lança ele como primeiro post;
        # senão espera o humano digitar o assunto na caixa de entrada
        if self._cfg.topic:
            await self._session.post_human(self._cfg.topic)

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if text:
            await self._session.post_human(text)

    async def consume_bus(self) -> None:
        q = self._queue
        log = self.query_one("#thread", RichLog)
        while True:
            ev = await q.get()
            if isinstance(ev, Post):
                self._posts.append(ev)
                log.write(format_post(ev))
                log.write("")  # respiro entre falas, separa cada participante
            elif isinstance(ev, AgentThinking):
                if ev.active:
                    log.write(format_thinking(ev.author))
            elif isinstance(ev, ErrorEvent):
                log.write(format_error(ev.source, ev.message))
            elif isinstance(ev, DiscussionEnded):
                log.write(format_ended(ev.reason))
                for t in self._engine_tasks:
                    t.cancel()
                self.exit()
                break

    async def action_quit_discussion(self) -> None:
        await self._session.end("manual")

    async def action_new_session(self) -> None:
        if self._build_engine is None:
            return
        # para de consumir o bus antigo ANTES de encerrar a sessão, senão o
        # próprio consume_bus veria o DiscussionEnded e sairia do app
        self._consumer.cancel()
        await self._session.end("new_session")
        for t in self._engine_tasks:
            t.cancel()
        await asyncio.gather(*self._engine_tasks, return_exceptions=True)

        log = self.query_one("#thread", RichLog)
        log.clear()
        self._posts.clear()
        log.write(format_notice(
            "nova sessão iniciada — digite o novo assunto na caixa de entrada"))

        self._attach_engine(self._build_engine())
        if self._cfg.topic:
            await self._session.post_human(self._cfg.topic)

    def action_toggle_mute(self) -> None:
        if self._player is not None:
            self._player.toggle_mute()

    def action_skip_audio(self) -> None:
        if self._player is not None:
            self._player.skip()

    def action_export_transcript(self) -> None:
        log = self.query_one("#thread", RichLog)
        path = f"agora_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"# Ágora — {self._cfg.topic}\n\n")
                for p in self._posts:
                    f.write(f"**{p.author}:** {p.content}\n\n")
        except OSError as e:
            log.write(format_error("export", str(e)))
            return
        log.write(format_notice(f"conversa exportada para {path}"))
