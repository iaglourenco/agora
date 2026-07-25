import unicodedata
from typing import Callable
from textual.widgets import Input
from textual_autocomplete import AutoComplete, DropdownItem, TargetState

from agora.core.events import Post

_MAX_REPLY_CANDIDATES = 20
_PREVIEW_LIMIT = 48


def _token_start(text: str, cursor: int) -> int:
    """Índice onde começa a 'palavra' sendo digitada até o cursor — o token
    ativo vai desse índice até `cursor`."""
    prefix = text[:cursor]
    idx = max(prefix.rfind(" "), prefix.rfind("\n"))
    return idx + 1


def _fold(text: str) -> str:
    """Tira acento (ex.: "Débora" -> "Debora") — sem isso o fuzzy match da
    lib falha quando o humano digita "deb" sem acento pra achar "Débora"
    (achado testando na unha: 'e' não casava com 'é')."""
    return "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )


def _preview(content: str, limit: int = _PREVIEW_LIMIT) -> str:
    return content if len(content) <= limit else content[:limit].rstrip() + "…"


class ChatAutoComplete(AutoComplete):
    """Autocomplete de dois triggers no campo de texto da TUI:

    - `@` em qualquer posição: sugere nomes dos agentes (pra `is_mentioned`
      reconhecer, ver `agora/core/triage.py` — este widget só ajuda a digitar,
      não muda a lógica de quem é mencionado).
    - `#` só na posição 0 do texto: sugere posts recentes pra responder,
      mesma regra do `_REPLY_RE` em `agora/tui/app.py` (só reconhece `#N` no
      começo da mensagem).
    """

    def __init__(
        self,
        target: Input,
        agent_names: Callable[[], list[str]],
        recent_posts: Callable[[], list[Post]],
        **kwargs,
    ) -> None:
        super().__init__(target, candidates=None, **kwargs)
        self._agent_names = agent_names
        self._recent_posts = recent_posts

    def _active_token(self, target_state: TargetState) -> str:
        text = target_state.text
        cursor = target_state.cursor_position
        start = _token_start(text, cursor)
        return text[start:cursor]

    def get_search_string(self, target_state: TargetState) -> str:
        token = self._active_token(target_state)
        if not token:
            return ""
        start = _token_start(target_state.text, target_state.cursor_position)
        if token[0] == "@":
            return token
        if token[0] == "#" and start == 0:
            return token
        return ""

    def get_candidates(self, target_state: TargetState) -> list[DropdownItem]:
        token = self._active_token(target_state)
        if not token:
            return []
        start = _token_start(target_state.text, target_state.cursor_position)
        if token[0] == "@":
            return [DropdownItem(f"@{name} ") for name in self._agent_names()]
        if token[0] == "#" and start == 0:
            recent = list(reversed(self._recent_posts()))[:_MAX_REPLY_CANDIDATES]
            return [
                DropdownItem(
                    main=f"#{p.seq} {p.author}: {_preview(p.content)}",
                    id=f"#{p.seq} ",
                )
                for p in recent
            ]
        return []

    def match(self, query: str, candidate: str) -> tuple[float, tuple[int, ...]]:
        return self._fuzzy_search.match(_fold(query), _fold(candidate))

    def _complete(self, option_index: int) -> None:
        """Sobrescreve o método da lib pra usar `option.id` (quando presente)
        como valor a inserir, em vez de `option.value` — precisa pra separar
        o texto EXIBIDO no dropdown de resposta (`#seq autor: prévia`) do
        texto de fato INSERIDO no input (só `#seq `)."""
        if not self.display or self.option_list.option_count == 0:
            return
        option = self.option_list.get_option_at_index(option_index)
        insert_value = option.id or option.value
        with self.prevent(Input.Changed):
            self.apply_completion(insert_value, self._get_target_state())
        self.post_completion()

    def apply_completion(self, value: str, state: TargetState) -> None:
        """Substitui só o token ativo pelo valor escolhido, preservando o
        resto da frase — o padrão da lib apaga o campo inteiro, o que
        funciona pra um campo de busca mas não pra uma mensagem de chat com
        texto antes/depois da menção."""
        text = state.text
        cursor = state.cursor_position
        start = _token_start(text, cursor)
        new_text = text[:start] + value + text[cursor:]
        target = self.target
        target.value = new_text
        target.cursor_position = start + len(value)
