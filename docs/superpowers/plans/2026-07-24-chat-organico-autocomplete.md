# Chat orgânico + autocomplete de resposta/menção — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tirar o conceito de "assunto fixo por sessão" (campo `topic`) do Ágora, e
adicionar autocomplete de `@menção` e `#resposta` no campo de texto da TUI.

**Architecture:** Parte 1 remove `topic` de `config.py`, `tui/app.py`,
`store/sqlite.py` e `__main__.py` — puramente subtrativo, sem mudar formato de
dados persistidos além de parar de popular um campo. Parte 2 adiciona um arquivo
novo (`agora/tui/autocomplete.py`) com uma subclasse de
`textual_autocomplete.AutoComplete`, montada ao lado do `Input` já existente em
`AgoraApp.compose()` — não toca em `Director`/`Agent`/`triage.py`.

**Tech Stack:** Python 3.11+, Textual 8.2.8 (instalado), `textual-autocomplete`
(novo), SQLite, PyYAML.

## Global Constraints

- Sem suite de testes automatizada no projeto (removida deliberadamente pelo
  usuário) — cada task verifica com execução real (scripts descartáveis via
  Bash, ou headless Textual `Pilot`), nunca com `pytest`/mocks permanentes.
  Não criar arquivos em `tests/` (o diretório nem existe hoje).
- Sem migração destrutiva de schema SQLite — a coluna `topic` continua
  existindo na tabela `sessions`, só para de ser lida/preenchida com
  conteúdo real.
- `textual-autocomplete` pinado como `>=4.0.6,<5` no `pyproject.toml` (a
  task 6 sobrescreve um método "privado" da lib — `_complete` — então
  travar o major evita quebra silenciosa numa versão futura).
- Todo texto de UI/prompt em português brasileiro, seguindo o tom já usado
  no resto do arquivo (ex.: mensagens de `format_notice`).

---

## Parte 1 — Remover `topic`

### Task 1: `agora/config.py` — tirar campo `topic`

**Files:**
- Modify: `agora/config.py:60-68` (dataclass `DiscussionConfig`), `:84-91`
  (`load_config`, leitura do YAML), `:155-157` (`return DiscussionConfig(...)`)

**Interfaces:**
- Produces: `DiscussionConfig` sem o atributo `topic` — todo código que
  referenciar `cfg.topic` (tasks 3 e 4) deixa de compilar até ser corrigido,
  o que é o comportamento desejado (força achar todos os usos).

- [ ] **Step 1: Remover o campo do dataclass**

Em `agora/config.py`, na classe `DiscussionConfig` (por volta da linha 61-62):

```python
@dataclass
class DiscussionConfig:
    human: HumanConfig
    limits: Limits
    agents: list[AgentConfig]
    rules: list[str] = field(default_factory=list)
    social: SocialConfig = field(default_factory=SocialConfig)
    director: DirectorConfig = field(default_factory=DirectorConfig)
```

(a linha `topic: str` foi removida)

- [ ] **Step 2: Remover a leitura do YAML em `load_config`**

Remove estas duas linhas (comentário + atribuição), logo no início do corpo de
`load_config`:

```python
    # topic é opcional: se ausente, o humano digita o assunto na hora, na TUI
    topic = str(raw.get("topic") or "")
```

- [ ] **Step 3: Remover `topic=topic` do construtor no fim de `load_config`**

```python
    return DiscussionConfig(human=human, limits=limits,
                            agents=agents, rules=rules, social=social,
                            director=director)
```

- [ ] **Step 4: Verificar com execução real (sem pytest)**

Rode isto (usa um YAML mínimo temporário, sem campo `topic`, e confirma que
carrega sem erro e sem o atributo):

```bash
./.venv/Scripts/python.exe -c "
from agora.config import load_config
import tempfile, os
yaml_content = '''
human:
  name: Teste
agents:
  - name: A
    model: llama3.1:8b
    persona: teste
'''
path = tempfile.mktemp(suffix='.yaml')
open(path, 'w', encoding='utf-8').write(yaml_content)
cfg = load_config(path)
assert not hasattr(cfg, 'topic'), 'topic ainda existe em DiscussionConfig'
print('OK: config carrega sem topic')
os.remove(path)
"
```
Expected: `OK: config carrega sem topic` (sem traceback).

- [ ] **Step 5: Commit**

```bash
git add agora/config.py
git commit -m "feat: remove campo topic do config — assunto nasce so do chat"
```

---

### Task 2: `agora/store/sqlite.py` — parar de gravar/ler `topic`

**Files:**
- Modify: `agora/store/sqlite.py:66-81` (`create_session`), `:101-105`
  (`list_sessions`)

**Interfaces:**
- Consumes: nada de `cfg.topic` (task 1 já removeu o atributo).
- Produces: `list_sessions(limit: int = 10) -> list[sqlite3.Row]` onde cada
  linha agora tem colunas `id, status, created_at, preview` (sem `topic`) —
  task 3 depende de `row["preview"]` existir.

- [ ] **Step 1: `create_session` grava `''` no lugar de `cfg.topic`**

Em `agora/store/sqlite.py`, dentro de `create_session`:

```python
    def create_session(self, cfg, config_path: str | None = None) -> int:
        cur = self._conn.execute(
            "INSERT INTO sessions (topic, config_path) VALUES (?,?)",
            ("", config_path),
        )
```
(resto do método continua igual — só a tupla de parâmetros mudou de
`(cfg.topic, config_path)` para `("", config_path)`)

- [ ] **Step 2: `list_sessions` devolve prévia da primeira mensagem em vez de `topic`**

```python
    def list_sessions(self, limit: int = 10) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT s.id, s.status, s.created_at, "
            "(SELECT content FROM posts WHERE session_id=s.id "
            " ORDER BY seq LIMIT 1) AS preview "
            "FROM sessions s ORDER BY s.id DESC LIMIT ?", (limit,),
        ).fetchall()
```

- [ ] **Step 3: Verificar com execução real**

```bash
./.venv/Scripts/python.exe -c "
import tempfile, os
from agora.store.sqlite import SqliteStore
from dataclasses import dataclass, field

@dataclass
class FakeAgent:
    name: str; persona: str = 'p'; model: str = 'm'

@dataclass
class FakeCfg:
    agents: list = field(default_factory=lambda: [FakeAgent('A')])

path = tempfile.mktemp(suffix='.db')
store = SqliteStore(path)
store.init_schema()
sid = store.create_session(FakeCfg(), config_path='x.yaml')
rows = store.list_sessions()
assert rows[0]['preview'] is None, 'sessao sem posts devia ter preview None'
from agora.core.events import Post
store.record(sid, Post(author='Q', content='oi pessoal', agent_id=None, seq=1))
rows = store.list_sessions()
assert rows[0]['preview'] == 'oi pessoal', rows[0]['preview']
print('OK: list_sessions devolve preview certo')
os.remove(path)
"
```
Expected: `OK: list_sessions devolve preview certo`.

- [ ] **Step 4: Commit**

```bash
git add agora/store/sqlite.py
git commit -m "feat: list_sessions mostra previa da 1a mensagem em vez de topic fixo"
```

---

### Task 3: `agora/__main__.py` — usar a prévia na listagem de `--resume`

**Files:**
- Modify: `agora/__main__.py:61-67` (`_resolve_resume`)

**Interfaces:**
- Consumes: `store.list_sessions()` retornando linhas com `preview` (task 2).

- [ ] **Step 1: Trocar `r['topic']` por `r['preview']` com fallback**

```python
    rows = store.list_sessions()
    if rows:
        print("Sessões disponíveis:", file=sys.stderr)
        for r in rows:
            preview = r["preview"] or "(sem mensagens ainda)"
            print(f"  {r['id']}: {preview[:60]!r} ({r['status']}, {r['created_at']})",
                  file=sys.stderr)
    return None
```

- [ ] **Step 2: Verificar com execução real**

```bash
./.venv/Scripts/python.exe -m agora run --db agora.db --resume 999999 2>&1 | tail -8
```
Expected: imprime `ERRO: sessão 999999 não encontrada...` seguido da lista de
sessões existentes, cada linha mostrando uma prévia de texto entre aspas (ou
`'(sem mensagens ainda)'`) — não deve aparecer `KeyError` nem `topic`.

- [ ] **Step 3: Commit**

```bash
git add agora/__main__.py
git commit -m "fix: listagem de --resume usa previa real em vez de topic"
```

---

### Task 4: `agora/tui/app.py` — tirar todo uso de `cfg.topic`

**Files:**
- Modify: `agora/tui/app.py:104-114` (`on_mount`), `:202-213`
  (`_generate_recap`), `:231-245` (`_write_export`), `:247-274`
  (`action_new_session`)

**Interfaces:**
- Consumes: `DiscussionConfig` sem `topic` (task 1).

- [ ] **Step 1: `on_mount` — remove auto-post do tópico e ajusta `sub_title`**

Substitui o método inteiro por:

```python
    async def on_mount(self) -> None:
        self.title = "Ágora"
        self.sub_title = f"conversa com {self._cfg.human.name}"
        self._reset_mood_cards()
        self._attach_engine(self._initial_engine)
        if self._resume_posts:
            self._replay_posts(self._resume_posts)
```

- [ ] **Step 2: `_generate_recap` — remove a linha "Assunto: ..."**

```python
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
```

- [ ] **Step 3: `_write_export` — cabeçalho usa timestamp em vez de tópico**

Troca a linha `f.write(f"# Ágora — {self._cfg.topic}\n\n")` por:

```python
                f.write(f"# Ágora — {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")
```
(`datetime` já está importado no topo do arquivo)

- [ ] **Step 4: `action_new_session` — remove o bloco de auto-post e ajusta a notice**

No fim do método, troca:

```python
        log.write(format_notice(
            "nova sessão iniciada — digite o novo assunto na caixa de entrada"))

        self._attach_engine(self._build_engine())
        if self._cfg.topic:
            await self._session.post_human(self._cfg.topic)
```

por:

```python
        log.write(format_notice("nova sessão iniciada"))

        self._attach_engine(self._build_engine())
```

- [ ] **Step 5: Verificar com execução real (headless, sem Ollama)**

```bash
./.venv/Scripts/python.exe -c "
import asyncio
from agora.tui.app import AgoraApp
from agora.config import DiscussionConfig, HumanConfig, Limits, AgentConfig, TriageConfig
from agora.core.bus import EventBus
from agora.core.session import Session
from dataclasses import dataclass, field

@dataclass
class FakeEngine:
    bus: object; session: object; tasks: list = field(default_factory=list)

cfg = DiscussionConfig(
    human=HumanConfig(name='Público', persona=None),
    limits=Limits(max_posts=60, quiescence_cycles=3, max_concurrent_gen=3),
    agents=[AgentConfig(name='A', model='m', persona='p', triage=TriageConfig(mentions=True, director_eligible=True))],
)
assert not hasattr(cfg, 'topic')
bus = EventBus()

class FakeStore:
    def record(self, *a, **k): pass
    def end_session(self, *a, **k): pass

session = Session(cfg, bus, FakeStore(), session_id=1)
engine = FakeEngine(bus=bus, session=session)

async def main():
    app = AgoraApp(cfg, engine, None, llm=None)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.sub_title == 'conversa com Público', app.sub_title
        print('OK: sub_title sem topic, app sobe sem crashar')

asyncio.run(main())
"
```
Expected: `OK: sub_title sem topic, app sobe sem crashar` (sem traceback).

- [ ] **Step 6: Commit**

```bash
git add agora/tui/app.py
git commit -m "feat: TUI para de tratar assunto como campo fixo de sessao"
```

---

### Task 5: Limpar `topic:` dos YAMLs de exemplo do repo

**Files:**
- Modify: `discussion.athos.yaml:1-2`, `discussion.gemini.yaml:1-2`

- [ ] **Step 1: Remover a linha `topic:` (e a linha em branco que sobra) do topo de cada arquivo**

`discussion.athos.yaml` — remove a linha 1 (`topic: "Ter filhos hoje em dia..."`)
e a linha 2 em branco, o arquivo passa a começar direto em `human:`.

`discussion.gemini.yaml` — mesma coisa, remove a linha 1
(`topic: "Dividir a conta no primeiro encontro..."`) e a linha 2 em branco.

- [ ] **Step 2: Verificar que ainda carregam**

```bash
./.venv/Scripts/python.exe -c "
from agora.config import load_config
load_config('discussion.athos.yaml')
load_config('discussion.gemini.yaml')
print('OK: os dois YAML carregam sem topic')
"
```
Expected: `OK: os dois YAML carregam sem topic`.

- [ ] **Step 3: Commit**

```bash
git add discussion.athos.yaml discussion.gemini.yaml
git commit -m "chore: tira campo topic morto dos yaml de exemplo"
```

---

## Parte 2 — Autocomplete de `@menção` e `#resposta`

### Task 6: Dependência + `agora/tui/autocomplete.py`

**Files:**
- Modify: `pyproject.toml` (dependencies)
- Create: `agora/tui/autocomplete.py`

**Interfaces:**
- Produces: `ChatAutoComplete(target: Input, agent_names: Callable[[], list[str]], recent_posts: Callable[[], list[Post]], **kwargs)` —
  um `Widget` do Textual (subclasse de `AutoComplete`), pronto pra ser dado
  `yield` em `compose()`. Task 7 consome exatamente essa assinatura.

- [ ] **Step 1: Adicionar a dependência**

Em `pyproject.toml`, dentro de `dependencies`:

```toml
dependencies = [
    "textual>=0.60",
    "httpx>=0.27",
    "pyyaml>=6.0",
    "textual-autocomplete>=4.0.6,<5",
]
```

Instala no venv do projeto:

```bash
./.venv/Scripts/python.exe -m pip install "textual-autocomplete>=4.0.6,<5"
```

- [ ] **Step 2: Criar `agora/tui/autocomplete.py`**

```python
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
```

- [ ] **Step 3: Verificar com execução real (headless, sem Ollama)**

```bash
./.venv/Scripts/python.exe -c "
import asyncio
from textual.app import App, ComposeResult
from textual.widgets import Input
from agora.tui.autocomplete import ChatAutoComplete
from agora.core.events import Post

class TestApp(App):
    def compose(self) -> ComposeResult:
        self.input = Input(id='human')
        yield self.input
        yield ChatAutoComplete(
            self.input,
            agent_names=lambda: ['Débora', 'Seu Osvaldo'],
            recent_posts=lambda: [
                Post(author='Q', content='oi pessoal', agent_id=None, seq=1),
                Post(author='Débora', content='eu acho que sim', agent_id=1, seq=2),
            ],
        )

async def main():
    app = TestApp()
    async with app.run_test() as pilot:
        # @mencao no meio da frase, preserva texto ao redor
        app.input.value = 'oi @Deb tudo bem'
        app.input.cursor_position = 7  # logo depois de '@Deb'
        await pilot.pause()
        ac = app.query_one(ChatAutoComplete)
        candidates = ac.get_candidates(ac._get_target_state())
        assert any(c.value.strip() == '@Débora' for c in candidates), candidates
        ac._complete(0)
        await pilot.pause()
        assert app.input.value == 'oi @Débora  tudo bem', repr(app.input.value)

        # #resposta só reconhecido na posicao 0
        app.input.value = '#1'
        app.input.cursor_position = 2
        await pilot.pause()
        search = ac.get_search_string(ac._get_target_state())
        assert search == '#1', search
        candidates = ac.get_candidates(ac._get_target_state())
        assert candidates and candidates[0].id == '#2 ', candidates  # mais recente primeiro
        ac._complete(0)
        await pilot.pause()
        assert app.input.value == '#2 ', repr(app.input.value)

        print('OK: token ativo, insercao e ordem dos candidatos certos')

asyncio.run(main())
"
```
Expected: `OK: token ativo, insercao e ordem dos candidatos certos` (sem
traceback/`AssertionError`).

Se `assert app.input.value == 'oi @Débora  tudo bem'` falhar por causa de
espaço duplo (o texto original já tinha um espaço depois de `@Deb` — ajuste o
teste pra cortar esse espaço ao montar `new_text`, ou aceite o espaço duplo
como comportamento esperado e ajuste a asserção pra bater com o valor real
impresso no traceback). O importante verificado aqui é que "oi " e " tudo
bem" (texto ao redor) sobrevivem à substituição.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml agora/tui/autocomplete.py
git commit -m "feat: adiciona ChatAutoComplete pra @mencao e #resposta"
```

---

### Task 7: Ligar `ChatAutoComplete` na `AgoraApp`

**Files:**
- Modify: `agora/tui/app.py:47-82` (`__init__`, `compose`)

**Interfaces:**
- Consumes: `ChatAutoComplete(target, agent_names, recent_posts, **kwargs)`
  (task 6).

- [ ] **Step 1: Guardar referência ao `Input` em `__init__`**

Em `AgoraApp.__init__`, logo após `self._recap: str | None = None`:

```python
        self._recap: str | None = None
        self._input: Input | None = None
```

- [ ] **Step 2: Importar `ChatAutoComplete` no topo do arquivo**

```python
from agora.tui.autocomplete import ChatAutoComplete
```

- [ ] **Step 3: Montar o widget em `compose()`**

Substitui o final de `compose()`:

```python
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
```

- [ ] **Step 4: Verificar com execução real (headless, sem Ollama — engine fake igual à task 4)**

```bash
./.venv/Scripts/python.exe -c "
import asyncio
from agora.tui.app import AgoraApp
from agora.tui.autocomplete import ChatAutoComplete
from agora.config import DiscussionConfig, HumanConfig, Limits, AgentConfig, TriageConfig
from agora.core.bus import EventBus
from agora.core.session import Session
from dataclasses import dataclass, field

@dataclass
class FakeEngine:
    bus: object; session: object; tasks: list = field(default_factory=list)

cfg = DiscussionConfig(
    human=HumanConfig(name='Público', persona=None),
    limits=Limits(max_posts=60, quiescence_cycles=3, max_concurrent_gen=3),
    agents=[AgentConfig(name='Débora', model='m', persona='p', triage=TriageConfig(mentions=True, director_eligible=True))],
)
bus = EventBus()

class FakeStore:
    def record(self, *a, **k): pass
    def end_session(self, *a, **k): pass

session = Session(cfg, bus, FakeStore(), session_id=1)
engine = FakeEngine(bus=bus, session=session)

async def main():
    app = AgoraApp(cfg, engine, None, llm=None)
    async with app.run_test() as pilot:
        await pilot.pause()
        ac = app.query_one(ChatAutoComplete)
        assert ac._agent_names() == ['Débora']
        input_widget = app.query_one('#human')
        await pilot.click(input_widget)
        await pilot.press('a', 't', '@')
        await pilot.pause()
        candidates = ac.get_candidates(ac._get_target_state())
        assert any('Débora' in c.value for c in candidates), candidates
        print('OK: ChatAutoComplete plugado na AgoraApp de verdade')

asyncio.run(main())
"
```
Expected: `OK: ChatAutoComplete plugado na AgoraApp de verdade`.

- [ ] **Step 5: Verificação end-to-end com Ollama real (headless)**

Confirma que digitar e ENVIAR uma mensagem normal continua funcionando (Enter
sem dropdown aberto não deve ser interceptado):

```bash
./.venv/Scripts/python.exe -c "
import asyncio
from agora.config import load_config
from agora.store.sqlite import SqliteStore
from agora.llm.ollama_client import OllamaClient
from agora.core.engine import build_session_engine
from agora.tui.app import AgoraApp
from agora.tui.autocomplete import ChatAutoComplete
import tempfile

async def main():
    store = SqliteStore(tempfile.mktemp(suffix='.db'))
    store.init_schema()
    cfg = load_config('discussion.athos.yaml')
    llm = OllamaClient()
    assert await llm.health(), 'ollama precisa estar rodando em localhost:11434 pra este check'
    engine = build_session_engine(cfg, store, llm, config_path='discussion.athos.yaml')
    app = AgoraApp(cfg, engine, None, llm)
    async with app.run_test() as pilot:
        await pilot.pause()
        input_widget = app.query_one('#human')
        await pilot.click(input_widget)
        await pilot.press(*'oi pessoal, bora comecar', 'enter')
        await pilot.pause(1.0)
        assert len(app._posts) >= 1, 'a mensagem do humano devia ter entrado no log'
        assert app._posts[0].content == 'oi pessoal, bora comecar'
        print('OK: mensagem normal ainda envia certo com autocomplete montado')
    for t in engine.tasks:
        t.cancel()
    await llm.aclose()

asyncio.run(main())
"
```
Expected: `OK: mensagem normal ainda envia certo com autocomplete montado`. Se
`llm.health()` falhar, suba o Ollama (`ollama serve`) antes de rodar este
step — não pule a verificação silenciosamente.

- [ ] **Step 6: Commit**

```bash
git add agora/tui/app.py
git commit -m "feat: liga autocomplete de @mencao/#resposta no campo de texto da TUI"
```

---

## Self-Review (feito pelo autor do plano)

- **Cobertura do spec:** Parte 1 (remoção de `topic` em config/tui/store/main/
  yaml de exemplo) → tasks 1-5. Parte 2 (dependência, widget novo, integração)
  → tasks 6-7. Nenhuma seção do spec ficou sem task correspondente.
- **Placeholders:** nenhum "TODO"/"implementar depois" — todo step tem código
  completo ou comando exato de verificação.
- **Consistência de tipos:** `ChatAutoComplete.__init__(target, agent_names,
  recent_posts, **kwargs)` (task 6) é chamado com exatamente essa assinatura
  na task 7. `list_sessions()` retorna `preview` (task 2) e é consumido como
  `r["preview"]` (task 3) — nomes batem.
