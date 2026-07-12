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
        ("ctrl+m", "toggle_mute", "Mute"),
        ("ctrl+s", "skip_audio", "Skip"),
        ("ctrl+e", "export_transcript", "Exportar"),
    ]

    def __init__(self, cfg, bus, session, player=None) -> None:
        super().__init__()
        self._cfg = cfg
        self._bus = bus
        self._session = session
        self._player = player
        self._consumer = None
        self._posts: list[Post] = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield RichLog(id="thread", wrap=True, markup=False)
        yield Input(placeholder=f"{self._cfg.human.name}, escreva aqui…", id="human")
        yield Footer()

    async def on_mount(self) -> None:
        self.title = "Ágora"
        self.sub_title = self._cfg.topic
        # assina o bus ANTES de qualquer publish, senão o tópico some do log
        self._queue = self._bus.subscribe()
        self._consumer = asyncio.create_task(self.consume_bus())
        # lança o tópico como primeiro post (dispara a discussão)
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
                self.exit()
                break

    async def action_quit_discussion(self) -> None:
        await self._session.end("manual")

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
