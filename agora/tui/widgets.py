import zlib
from rich.text import Text
from agora.core.events import Post

# paleta reservada a agentes; evita vermelho/amarelo/verde/branco (usados
# para erro, encerramento, aviso e humano, respectivamente)
_PALETTE = [
    "bright_cyan",
    "bright_magenta",
    "bright_blue",
    "orange3",
    "turquoise2",
    "plum2",
    "deep_sky_blue1",
    "hot_pink",
]

BEAT_EMOJI = {
    "challenge": "💢",
    "concede": "🤝",
    "ask_question": "❓",
    "joke": "😂",
    "tell_story": "📖",
    "change_subject": "🔥",
    "support": "👍",
}

_MOOD_LABELS = {
    "patience": "paciência",
    "confidence": "confiança",
    "annoyance": "irritação",
    "interest": "interesse",
}

_BEAT_LABELS = {
    "challenge": "desafio",
    "concede": "concessão",
    "ask_question": "pergunta",
    "joke": "piada",
    "tell_story": "história",
    "change_subject": "muda assunto",
    "support": "apoio",
}

_BAR_BLOCKS = 10


def format_legend() -> Text:
    """Legenda dos emojis de beat, uma linha fixa de referência na TUI."""
    text = Text("Legenda: ", style="dim")
    parts = [f"{BEAT_EMOJI[k]} {label}" for k, label in _BEAT_LABELS.items()]
    text.append("   ".join(parts), style="dim")
    return text


def mood_face(state: dict) -> str:
    """Rosto que resume o humor num emoji só — prioriza o traço mais
    dramático em vez de tentar combinar todas as dimensões de uma vez."""
    annoyance = state.get("annoyance", 0.0)
    patience = state.get("patience", 0.0)
    confidence = state.get("confidence", 0.0)
    interest = state.get("interest", 0.0)

    if annoyance >= 67:
        return "😠"
    if patience < 34 and annoyance >= 34:
        return "😤"
    if confidence < 34:
        return "😟"
    if interest >= 67 and confidence >= 67:
        return "😄"
    if interest < 34:
        return "😐"
    return "🙂"


def _bar_color(value: float, invert: bool = False) -> str:
    """Cor por limiar — mesmos cortes de `emotion._label` (<34, 34-66, >=67).
    `invert` inverte a leitura porque, ao contrário das outras dimensões,
    annoyance alto é ruim (vermelho), não bom."""
    low, mid, high = ("red", "yellow", "green")
    if invert:
        low, high = high, low
    if value < 34:
        return low
    if value < 67:
        return mid
    return high


def mood_bars(state: dict) -> Text:
    """4 barrinhas coloridas, uma por dimensão de humor."""
    text = Text()
    for i, (key, label) in enumerate(_MOOD_LABELS.items()):
        value = max(0.0, min(100.0, state.get(key, 0.0)))
        filled = round(value / 100 * _BAR_BLOCKS)
        bar = "█" * filled + "░" * (_BAR_BLOCKS - filled)
        color = _bar_color(value, invert=(key == "annoyance"))
        if i:
            text.append("\n")
        text.append(f"{label:<10}", style="dim")
        text.append(bar, style=color)
        text.append(f" {value:.0f}", style="dim")
    return text


def format_tension(avg_annoyance: float) -> Text:
    if avg_annoyance < 34:
        label = "calmo"
    elif avg_annoyance < 67:
        label = "tenso"
    else:
        label = "pegando fogo"
    text = Text("Tensão do grupo: ", style="dim")
    text.append(label, style=f"bold {_bar_color(avg_annoyance, invert=True)}")
    return text


def color_for(name: str) -> str:
    """Cor estável por nome: o mesmo agente sempre aparece com a mesma cor."""
    idx = zlib.crc32(name.encode("utf-8")) % len(_PALETTE)
    return _PALETTE[idx]


def format_post(post: Post, quoted: Post | None = None) -> Text:
    """Post com autor destacado — marcador e cor diferentes para humano
    (sempre branco, "»") e agentes (cor estável por nome, "·"). `quoted`,
    se fornecido, desenha uma citação estilo WhatsApp acima da fala (só
    quando a resposta pula pra trás na conversa — ver `AgoraApp`, que só
    passa `quoted` nesse caso, senão toda fala em sequência normal viraria
    citação redundante da anterior)."""
    text = Text()
    if quoted is not None:
        preview = quoted.content if len(quoted.content) <= 60 else quoted.content[:60].rstrip() + "…"
        text.append(f"↳ respondendo #{quoted.seq} {quoted.author}: ", style="dim italic")
        text.append(preview, style="dim italic")
        text.append("\n")
    if post.agent_id is None:
        text.append("» ", style="bold white")
        text.append(post.author, style="bold white underline")
    else:
        style = f"bold {color_for(post.author)}"
        text.append("· ", style=style)
        text.append(post.author, style=style)
    if post.beat and post.beat in BEAT_EMOJI:
        text.append(f" {BEAT_EMOJI[post.beat]}")
    text.append(f" #{post.seq}", style="dim")
    text.append(": ")
    text.append(post.content)
    return text


def format_thinking(author: str) -> Text:
    return Text(f"… {author} está digitando", style="dim italic blink")


def format_error(source: str, message: str) -> Text:
    return Text(f"[erro:{source}] {message}", style="bold red")


def format_ended(reason: str) -> Text:
    return Text(f"— discussão encerrada ({reason}) —", style="bold yellow")


def format_notice(message: str) -> Text:
    return Text(f"✓ {message}", style="bold green")


def format_recap(text: str) -> Text:
    out = Text("📋 Recap da discussão\n", style="bold cyan")
    out.append(text.strip(), style="italic")
    return out
