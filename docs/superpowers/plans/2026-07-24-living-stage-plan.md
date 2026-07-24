# Plano de implementação — Living Stage + Discussão Autônoma

Spec: `docs/superpowers/specs/2026-07-24-living-stage-design.md`

## 1. `agora/core/events.py`
- Adicionar campo `beat: str | None = None` em `Post`.
- Adicionar dataclass `EmotionChanged` com `states: dict[str, dict[str, float]]`
  e `total_delta: float = 0.0`.
- Incluir `EmotionChanged` na union `Event`.

## 2. `agora/config.py`
- `Limits`: novo campo `autonomous_interval_seconds: float = 8.0`.
- `load_config`: ler `limits.autonomous_interval_seconds` (default 8.0).

## 3. `agora/core/agent.py`
- Em `_speak`, ao publicar o `Post`, passar `beat=beat` (o parâmetro já
  existe na assinatura do método).

## 4. `agora/core/director.py`
- Construtor: novo parâmetro `autonomous_interval: float = 8.0`, guardado
  em `self._autonomous_interval`.
- `run()`:
  - trocar `ev = await q.get()` por
    `ev = await asyncio.wait_for(q.get(), timeout=self._autonomous_interval)`
    dentro de um `try/except asyncio.TimeoutError`.
  - novo estado local `auto_pending = False`.
  - no `except TimeoutError`: se `history` não vazio, `self._eligible` não
    vazio e `not auto_pending` → zera `focus = None`, zera `streak = 0`,
    chama `await self._plan_and_dispatch(history[-1], history)`, seta
    `auto_pending = True`. Senão só `continue`.
  - no branch normal de `Post`: no topo do processamento de qualquer `Post`
    (antes da lógica existente), `auto_pending = False`.
  - tratar `ErrorEvent` recebido no loop principal (hoje só é publicado por
    `_plan_and_dispatch`, mas o loop do Director não escuta o próprio bus
    pra isso — na prática `_plan_and_dispatch` já roda dentro do mesmo
    método, então: sempre que `_plan_and_dispatch` lançar/capturar erro
    internamente, o `auto_pending` já deve ter sido setado só depois da
    tentativa de dispatch; garantir que mesmo em caso de exceção capturada
    dentro de `_plan_and_dispatch` o fallback `random.choice` ainda publica
    um `SpeakerChosen` normalmente, então o ciclo sempre avança e
    `auto_pending` será limpo pelo próximo `Post`). Não precisa de tratamento
    extra de `ErrorEvent` no loop principal — o fallback já existente cobre
    o caso de falha do planejador.
- `_plan_and_dispatch()`: calcular `total_delta = sum(abs(v) for dims in
  deltas.values() for v in dims.values())` antes de aplicar; depois de
  `self._emotion.apply_deltas(deltas)`, publicar
  `EmotionChanged(states={name: asdict(self._emotion.get(name).clamped())
  for name in self._names}, total_delta=total_delta)` — publicar mesmo
  quando `deltas` vier vazio (states ainda são úteis pra TUI inicial/decay).

## 5. `agora/core/engine.py`
- Passar `autonomous_interval=cfg.limits.autonomous_interval_seconds` ao
  construir `Director`.

## 6. `agora/tui/widgets.py`
- `BEAT_EMOJI` dict (challenge💢 concede🤝 ask_question❓ joke😂
  tell_story📖 change_subject🔥 support👍).
- `mood_bars(state: dict[str, float]) -> Text`: 4 barras curtas
  (ex.: `█████░░░░░` 10 blocos) uma por dimensão, cor por limiar (<34 red,
  34-66 yellow, >=67 green — patience/confidence/interest "alto = bom";
  annoyance inverte a leitura de cor mas mesma escala de barra).
- `format_post`: se `post.beat` e `post.beat in BEAT_EMOJI`, colar
  `f" {BEAT_EMOJI[post.beat]}"` depois do nome do autor.
- `format_thinking`: `style="dim italic blink"`.
- `format_tension(avg_annoyance: float) -> Text`: rótulo calmo/tenso/pegando
  fogo (mesmos limiares).

## 7. `agora/tui/app.py`
- `compose()`: adicionar `Horizontal` no topo com um `Static(id=f"mood-
  {agent.name}")` por agente em `self._cfg.agents`, mais
  `Static(id="tension")`. Vem antes do `RichLog`.
- `on_mount`: inicializar cada card com `mood_bars` na baseline
  (`emotion.BASELINE`) e tensão "calmo".
- `consume_bus`: tratar `EmotionChanged` → atualizar cada `Static` de
  card com `mood_bars(states[name])`, atualizar `#tension` com
  `format_tension(media de annoyance)`; se `total_delta` for o maior já
  visto na sessão (`self._highlight_score`), guardar `self._highlight =
  self._posts[-1]` (o post mais recente) e `self._highlight_score =
  total_delta`.
- Novo binding `("ctrl+h", "export_highlight", "Momento marcante")`.
- `action_export_highlight`: se `self._highlight` for `None`, escreve aviso
  "sem momento marcante ainda" no log; senão chama `self.save_screenshot()`
  (Textual nativo) e escreve notice com o nome do arquivo gerado.
- Resetar `self._highlight`/`self._highlight_score` em `action_new_session`
  junto dos outros resets de estado.

## 8. Novo YAML `discussion.viral.yaml`
- Tópico fixo provocador e leve (ex. pizza de abacaxi, ou outro assunto
  cotidiano com potencial de discórdia divertida — critério do
  implementador, seguindo o tom informal do `discussion.local.yaml`).
- 4 agentes com personas bem opostas (reaproveitar o estilo dos 3 já
  existentes em `discussion.local.yaml` + 1 novo).
- `limits.autonomous_interval_seconds: 6`, `limits.max_posts: 200`.

## Ordem de execução
1-5 (backend/eventos) → 6-7 (TUI) → 8 (YAML). Testar rodando de verdade com
ollama ao final (sem pytest, conforme convenção do projeto).
