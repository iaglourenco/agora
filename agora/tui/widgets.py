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


def color_for(name: str) -> str:
    """Cor estável por nome: o mesmo agente sempre aparece com a mesma cor."""
    idx = zlib.crc32(name.encode("utf-8")) % len(_PALETTE)
    return _PALETTE[idx]


def format_post(post: Post) -> Text:
    """Post com autor destacado — marcador e cor diferentes para humano
    (sempre branco, "»") e agentes (cor estável por nome, "·")."""
    text = Text()
    if post.agent_id is None:
        text.append("» ", style="bold white")
        text.append(post.author, style="bold white underline")
    else:
        style = f"bold {color_for(post.author)}"
        text.append("· ", style=style)
        text.append(post.author, style=style)
    text.append(": ")
    text.append(post.content)
    return text


def format_thinking(author: str) -> Text:
    return Text(f"… {author} está digitando", style="dim italic")


def format_error(source: str, message: str) -> Text:
    return Text(f"[erro:{source}] {message}", style="bold red")


def format_ended(reason: str) -> Text:
    return Text(f"— discussão encerrada ({reason}) —", style="bold yellow")


def format_notice(message: str) -> Text:
    return Text(f"✓ {message}", style="bold green")
