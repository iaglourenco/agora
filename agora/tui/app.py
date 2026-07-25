import asyncio
import re
from datetime import datetime
from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.widgets import Header, Footer, Input, RichLog, Static
from agora.core.emotion import BASELINE
from agora.core.events import (
    Post, DiscussionEnded, ErrorEvent, AgentThinking, EmotionChanged,
)
from agora.tui.widgets import (
    format_post, format_thinking, format_error, format_ended, format_notice,
    mood_bars, format_tension, format_legend, mood_face, format_recap,
)
from agora.tui.autocomplete import ChatAutoComplete

_END_COMMANDS = ("/encerrar", "/fim")
# "#12 texto" -> responde diretamente ao post #12 (estilo WhatsApp)
_REPLY_RE = re.compile(r"^#(\d+)\s+(.+)$", re.DOTALL)


def _mood_id(name: str) -> str:
    """Ids do Textual só aceitam letras/números/_/- ASCII (nomes de agente
    podem ter espaço, ex. "Seu Osvaldo", ou acento, ex. "Débora") — troca
    qualquer caractere fora disso por "_". `isalnum()` sozinho não bastava:
    é unicode-aware e deixa passar acento ("é".isalnum() é True em Python),
    mas o Textual só aceita ASCII."""
    return "mood-" + "".join(c if c.isascii() and c.isalnum() else "_" for c in name)


class AgoraApp(App):
    CSS = (
        "RichLog { height: 1fr; } Input { dock: bottom; } "
        "#mood-bar { height: auto; dock: top; } "
        "#mood-bar Static { width: 1fr; border: round $panel; padding: 0 1; } "
        "#legend { height: 1; dock: top; } "
        "#typing { height: 1; }"
    )
    BINDINGS = [
        ("ctrl+c", "end_discussion", "Encerrar discussão"),
        ("ctrl+q", "quit_app", "Sair"),
        ("ctrl+n", "new_session", "Nova sessão"),
        ("ctrl+e", "export_transcript", "Exportar"),
        ("ctrl+h", "export_highlight", "Momento marcante"),
    ]

    def __init__(self, cfg, engine, build_engine, llm, resume_posts=None) -> None:
        super().__init__()
        self._cfg = cfg
        self._initial_engine = engine
        self._build_engine = build_engine
        self._llm = llm
        self._resume_posts = resume_posts or []
        self._bus = None
        self._session = None
        self._engine_tasks: list = []
        self._consumer = None
        self._posts: list[Post] = []
        # linha (em `RichLog.lines`) onde cada post começou — usado por
        # action_export_highlight pra rolar até o momento marcante
        self._post_lines: dict[int, int] = {}
        self._posts_by_seq: dict[int, Post] = {}
        self._highlight: Post | None = None
        self._highlight_score: float = 0.0
        # discussão encerrada (comando/quiescência/max_posts), mas app segue
        # aberto mostrando o recap — não aceita mais texto até nova sessão
        self._discussion_over = False
        self._recap: str | None = None
        self._input: Input | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="mood-bar"):
            for a in self._cfg.agents:
                yield Static(id=_mood_id(a.name))
            yield Static(id="tension")
        yield Static(format_legend(), id="legend")
        yield RichLog(id="thread", wrap=True, markup=False)
        yield Static(id="typing")
        self._input = Input(
            placeholder=(f"{self._cfg.human.name}, escreva aqui… "
                        "(#12 texto = responder à #12, @nome = mencionar)"),
            id="human")
        yield self._input
        yield ChatAutoComplete(
            self._input,
            agent_names=lambda: [a.name for a in self._cfg.agents],
            recent_posts=lambda: self._posts,
        )
        yield Footer()

    def _mood_card(self, name: str, state: dict) -> Text:
        card = Text(f"{mood_face(state)} {name}\n", style="bold")
        card.append_text(mood_bars(state))
        return card

    def _reset_mood_cards(self) -> None:
        # cards nascem na linha de base, antes do primeiro EmotionChanged chegar
        for a in self._cfg.agents:
            self.query_one(f"#{_mood_id(a.name)}", Static).update(
                self._mood_card(a.name, BASELINE))
        self.query_one("#tension", Static).update(format_tension(BASELINE["annoyance"]))

    def _attach_engine(self, engine) -> None:
        self._bus = engine.bus
        self._session = engine.session
        self._engine_tasks = engine.tasks
        # assina o bus ANTES de qualquer publish, senão o tópico some do log
        self._queue = self._bus.subscribe()
        self._consumer = asyncio.create_task(self.consume_bus())

    async def on_mount(self) -> None:
        self.title = "Ágora"
        self.sub_title = f"conversa com {self._cfg.human.name}"
        self._reset_mood_cards()
        self._attach_engine(self._initial_engine)
        if self._resume_posts:
            self._replay_posts(self._resume_posts)

    def _replay_posts(self, posts: list[Post]) -> None:
        """Reconstrói o log com posts de uma sessão retomada — só desenha na
        tela, não republica no bus (já foram processados na sessão original)."""
        log = self.query_one("#thread", RichLog)
        for p in posts:
            self._append_post(log, p)
        log.write(format_notice(f"sessão retomada ({len(posts)} mensagens carregadas)"))

    def _append_post(self, log: RichLog, post: Post) -> None:
        """Escreve um post no log, com citação estilo WhatsApp só quando a
        resposta pula pra trás na conversa (não é simplesmente a última
        fala — isso seria óbvio e viraria ruído visual em toda mensagem,
        já que agentes sempre carregam `in_reply_to` internamente)."""
        prev_seq = self._posts[-1].seq if self._posts else None
        quoted = None
        if post.in_reply_to is not None and post.in_reply_to != prev_seq:
            quoted = self._posts_by_seq.get(post.in_reply_to)
        self._posts.append(post)
        self._posts_by_seq[post.seq] = post
        self._post_lines[post.seq] = len(log.lines)
        log.write(format_post(post, quoted))
        log.write("")  # respiro entre falas, separa cada participante

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text or self._discussion_over:
            return
        if text.lower() in _END_COMMANDS:
            await self._session.end("manual")
            return
        m = _REPLY_RE.match(text)
        if m:
            seq = int(m.group(1))
            if seq not in self._posts_by_seq:
                self.query_one("#thread", RichLog).write(
                    format_error("responder", f"sem mensagem #{seq} pra responder"))
                return
            await self._session.post_human(m.group(2).strip(), in_reply_to=seq)
            return
        await self._session.post_human(text)

    async def consume_bus(self) -> None:
        q = self._queue
        log = self.query_one("#thread", RichLog)
        while True:
            ev = await q.get()
            if isinstance(ev, Post):
                self._append_post(log, ev)
            elif isinstance(ev, AgentThinking):
                typing = self.query_one("#typing", Static)
                typing.update(format_thinking(ev.author) if ev.active else "")
            elif isinstance(ev, ErrorEvent):
                log.write(format_error(ev.source, ev.message))
            elif isinstance(ev, EmotionChanged):
                for name, state in ev.states.items():
                    widget = self.query_one(f"#{_mood_id(name)}", Static)
                    widget.update(self._mood_card(name, state))
                if ev.states:
                    avg_annoyance = (
                        sum(s.get("annoyance", 0.0) for s in ev.states.values())
                        / len(ev.states)
                    )
                    self.query_one("#tension", Static).update(format_tension(avg_annoyance))
                # maior magnitude de mudança já vista na sessão -> vira o
                # "momento marcante" (o post mais recente motivou este ciclo)
                if self._posts and ev.total_delta > self._highlight_score:
                    self._highlight = self._posts[-1]
                    self._highlight_score = ev.total_delta
            elif isinstance(ev, DiscussionEnded):
                log.write(format_ended(ev.reason))
                for t in self._engine_tasks:
                    t.cancel()
                self.query_one("#typing", Static).update("")
                self._discussion_over = True
                await self._show_recap(log)
                break

    async def action_end_discussion(self) -> None:
        await self._session.end("manual")

    def action_quit_app(self) -> None:
        for t in self._engine_tasks:
            t.cancel()
        self.exit()

    async def _generate_recap(self) -> str:
        transcript = "\n".join(f"{p.author}: {p.content}" for p in self._posts)
        prompt = (
            "Você acabou de assistir a esta discussão em grupo (transcrição "
            f"completa abaixo).\n\n{transcript}\n\n"
            "Escreva um recap curto (4 a 8 frases, português brasileiro) do "
            "que foi discutido: principais pontos de cada participante, quem "
            "discordou de quem, e como a conversa evoluiu ou terminou. Não "
            "repita falas literalmente, resuma."
        )
        return await self._llm.generate(self._cfg.director.model, prompt)

    async def _show_recap(self, log) -> None:
        if not self._posts:
            log.write(format_notice("sem conteúdo pra recap"))
            return
        log.write(format_notice("gerando recap da discussão..."))
        try:
            self._recap = await self._generate_recap()
            log.write(format_recap(self._recap))
        except Exception as e:
            self._recap = None
            log.write(format_error("recap", str(e)))
        path = self._write_export(log)
        if path:
            log.write(format_notice(
                f"discussão exportada para {path} · Ctrl+N nova sessão · Ctrl+Q sair"))

    def _write_export(self, log=None) -> str | None:
        path = f"agora_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"# Ágora — {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")
                for p in self._posts:
                    beat = f" _{p.beat}_" if p.beat else ""
                    f.write(f"**{p.author}:**{beat} {p.content}\n\n")
                if self._recap:
                    f.write("---\n\n## Recap\n\n" + self._recap.strip() + "\n")
        except OSError as e:
            if log is not None:
                log.write(format_error("export", str(e)))
            return None
        return path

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
        self._post_lines.clear()
        self._posts_by_seq.clear()
        self._highlight = None
        self._highlight_score = 0.0
        self._discussion_over = False
        self._recap = None
        self._reset_mood_cards()
        self.query_one("#typing", Static).update("")
        log.write(format_notice("nova sessão iniciada"))

        self._attach_engine(self._build_engine())

    def action_export_transcript(self) -> None:
        log = self.query_one("#thread", RichLog)
        path = self._write_export(log)
        if path:
            log.write(format_notice(f"conversa exportada para {path}"))

    def action_export_highlight(self) -> None:
        log = self.query_one("#thread", RichLog)
        if self._highlight is None:
            log.write(format_notice("sem momento marcante ainda"))
            return
        line_no = self._post_lines.get(self._highlight.seq)
        if line_no is not None:
            log.scroll_to(y=line_no, animate=False, immediate=True)
        path = self.save_screenshot()
        log.write(format_notice(f"momento marcante exportado para {path}"))
