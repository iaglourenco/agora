# Chat orgânico + autocomplete de resposta/menção

## Contexto

Hoje o YAML de discussão tem um campo `topic` opcional: se presente, é auto-postado
como a primeira fala da sessão; se ausente, a TUI espera o humano digitar o assunto
na primeira mensagem — mas trata essa primeira mensagem de forma implícita (a
sub_title, o recap e o export continuam se referindo a "o assunto", como se
existisse um tema fixo por sessão).

Separadamente, o sistema de resposta direta (`#12 texto` responde ao post #12) e a
menção por nome (`@Nome` ou só `Nome` — ver `agora/core/triage.py`) exigem que o
humano lembre de cabeça o número do post ou o nome exato do agente. Investigação no
`agora.db` mostrou que o campo `in_reply_to` é gravado corretamente na quase
totalidade dos casos — o problema relatado não é de integridade de dados, é de
usabilidade: digitar o número/nome certo de memória é chato e propenso a erro.

## Objetivo

1. Tirar a ideia de "assunto fixo por sessão" do sistema: a conversa começa livre,
   como um chat, e o que quer que emerja da primeira mensagem do humano em diante
   *é* a conversa — nada precisa ser configurado ou digitado como "o tema".
2. Adicionar autocomplete no campo de texto da TUI para os dois casos que já
   existem hoje (responder a um post específico com `#N`, mencionar um agente com
   `@Nome`), sem mudar a lógica que já interpreta esses dois formatos.

## Fora de escopo

- Não mexe na lógica de quem responde o quê (`Director`, `Agent._speak`,
  `in_reply_to`) — o problema ali é de qualidade de prompt/conteúdo gerado pelo
  modelo, não de UI, e já foi tratado à parte (commits anteriores). Confirmado com
  o usuário que o pedido aqui é só UX de digitação.
- Não adiciona nova tabela/coluna no banco.

## Parte 1 — Remover `topic`

### `agora/config.py`
- Remove o campo `topic: str` de `DiscussionConfig` e a leitura de
  `raw.get("topic")` em `load_config`.

### `agora/tui/app.py`
- `on_mount`: remove o bloco `elif self._cfg.topic: await
  self._session.post_human(self._cfg.topic)`. A primeira mensagem sempre vem do
  humano digitando no campo — sem fala automática de abertura.
- `action_new_session`: remove o mesmo padrão (`if self._cfg.topic: ...`) e a
  notice "digite o novo assunto na caixa de entrada" vira só "nova sessão
  iniciada".
- `sub_title`: deixa de referenciar `self._cfg.topic`; vira sempre
  `f"conversa com {self._cfg.human.name}"`, já que não há mais assunto fixo pra
  mostrar.
- `_generate_recap`: remove a linha `Assunto: {self._cfg.topic or '...'}` do
  prompt — o recap já lê a transcrição completa, não perde contexto nenhum.
- `_write_export`: o cabeçalho do markdown exportado deixa de ser
  `# Ágora — {topic}` e vira `# Ágora — {timestamp da exportação}`.

### `agora/store/sqlite.py`
- Mantém a coluna `topic TEXT NOT NULL` no schema existente (evita migração
  destrutiva em bancos já criados) — `create_session` passa a gravar sempre
  `''` em vez de `cfg.topic` (campo deixou de existir na config).
- `list_sessions`: em vez de devolver a coluna `topic` (que agora está sempre
  vazia para sessões novas), faz um `LEFT JOIN` com o primeiro post
  (`MIN(seq)`) de cada sessão e devolve esse conteúdo como prévia. Sessões sem
  nenhum post ainda mostram `None`/vazio.

### `agora/__main__.py`
- `_resolve_resume`: troca `r['topic'][:60]` pela prévia vinda de
  `list_sessions` (com fallback tipo `"(sem mensagens ainda)"` quando vazia).

## Parte 2 — Autocomplete

### Dependência nova
- `textual-autocomplete>=4.0.6` no `pyproject.toml` (compatível com
  `textual>=2.0.0`; o projeto já usa Textual 8.2.8 instalado).

### Novo arquivo: `agora/tui/autocomplete.py`
Uma única subclasse de `textual_autocomplete.AutoComplete`, montada junto do
`Input` humano em `AgoraApp.compose()`, cobrindo os dois triggers:

- **Detecção do token ativo** (`get_search_string`): olha o texto até o cursor,
  acha o último espaço/quebra de linha antes dele, e considera "token ativo" o
  que sobrou depois disso. Só retorna algo não-vazio (ativando o dropdown) se
  esse token começar com `@` (em qualquer posição do texto) ou com `#` **e**
  estiver na posição 0 do texto inteiro (mesma regra do `_REPLY_RE` atual, que
  só reconhece `#N` no começo da mensagem).

- **`@Nome` → menção**: candidatos vêm de `[a.name for a in cfg.agents]`
  (função passada no construtor, lida no momento — não precisa recarregar
  nada). Cada candidato mostra `@Nome`. Filtragem por fuzzy match já embutida
  na lib.

- **`#N` → responder**: candidatos vêm dos últimos ~20 posts guardados em
  `AgoraApp._posts` (mais recente primeiro). Cada candidato **exibe**
  `#seq autor: prévia (até ~40 caracteres)`, mas o valor realmente inserido no
  input é só `#seq ` — guardado no `id` do `DropdownItem`, não no `main`
  (que serve pro texto exibido/filtrado). Isso exige sobrescrever o método
  interno que decide o que inserir (`_complete`) pra usar `option.id` quando
  presente, em vez do `option.value` padrão da lib.

- **`apply_completion` customizado**: o padrão da lib apaga o campo inteiro e
  insere só a completion (assume que o Input é só uma busca). Aqui a
  mensagem pode ter texto antes/depois do token (ex.: "concordo com @Deb sobre
  isso") — o override substitui só o token ativo (do último espaço até o
  cursor) pelo valor escolhido, preservando o resto da frase e reposicionando
  o cursor logo depois do texto inserido.

- Navegação por teclado (↑/↓ pra mover, Enter/Tab pra confirmar, Escape pra
  fechar) vem de graça da biblioteca — Enter só confirma a seleção quando o
  dropdown está visível, não conflita com o submit normal do Input (que já é
  tratado por `on_input_submitted`).

### Sem mudança em
- `agora/core/triage.py` (`is_mentioned`) — continua igual, autocomplete só
  ajuda a digitar o que ele já reconhece.
- O regex `_REPLY_RE` em `agora/tui/app.py` — continua igual, autocomplete só
  garante que `#N ` na frente do texto vem formatado certo.

## Testes

Sem suite de testes automatizados no projeto (removida deliberadamente —
verificação é via execução real com Ollama). Verificação desta feature: rodar
`agora run <config>` de verdade, abrir a TUI, digitar `@` e `#` no campo e
conferir visualmente o dropdown, a filtragem, a inserção e que o envio
(Enter sem dropdown aberto) continua funcionando como antes.
