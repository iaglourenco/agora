# Living Stage + Discussão Autônoma

Data: 2026-07-24

## Contexto

Ágora já roda debates multiagente locais (ollama + Piper) numa TUI Textual.
O Director já calcula humor por agente (`EmotionStore`) e escolhe "beats"
dramáticos (challenge/concede/joke/...) a cada turno, mas nada disso aparece
na tela — é só contexto pro prompt do LLM. Além disso, hoje o Director só
despacha um próximo falante em reação a um `Post` (humano ou agente); depois
de `max_agent_streak` posts seguidos de agente, ele para de despachar e a
sessão fica parada esperando o humano digitar algo — não existe nenhum
mecanismo de continuação por tempo.

Objetivo desta mudança: (1) tornar visível o que já é computado (humor,
beat, tensão do grupo) numa TUI mais viva e divertida de assistir, com
exportação de "momento marcante" como imagem compartilhável; (2) fazer os
agentes conversarem sozinhos, de forma independente do humano, usando um
temporizador — sem deixar de responder bem quando o humano participa; (3)
um YAML de exemplo novo, mais divertido, pensado pra essa autonomia.

## Parte 1 — Discussão autônoma por tempo

**Problema atual:** `Director.run` só processa `Post`. Quando `streak >=
max_agent_streak`, ele simplesmente não despacha mais nada (`continue`) e
fica esperando pra sempre até o humano postar. `Session.watch_quiescence`
existe no código mas **nunca é instanciado como task** em
`engine.build_session_engine` — é código morto hoje.

**Mudança:** o Director passa a usar `asyncio.wait_for(q.get(), timeout=...)`
no seu próprio loop (mesmo padrão que `watch_quiescence` já usa). Quando o
timeout estoura (ninguém postou nada, humano ou agente, dentro do
intervalo):

- se não há histórico ainda, ou não há agentes elegíveis, ou uma resposta
  autônoma já está pendente (guarda contra dispatch duplicado), não faz nada;
- senão, dispara `_plan_and_dispatch` usando o último post do histórico como
  gatilho — igual ao que já acontece numa cascata normal — e zera `focus`
  (some o "foco" de conversa 1:1 depois de um silêncio, reabrindo pro grupo)
  e zera `streak` (o freio de rajada é sobre resposta imediata em cadeia, não
  sobre uma continuação espaçada por tempo).

**Guarda contra dispatch duplicado:** flag `self._auto_pending: bool`.
Fica `True` logo após um dispatch autônomo; some (`False`) assim que um
`Post` ou `ErrorEvent` novo chega (confirma que o ciclo avançou ou falhou).
Enquanto `True`, novos timeouts não disparam outro dispatch — evita empilhar
vários `SpeakerChosen` se a geração do modelo demorar mais que o intervalo.

**Config nova** (`Limits`, mesmo padrão dos campos existentes):

```yaml
limits:
  autonomous_interval_seconds: 8.0   # silêncio (sem post) por esse tempo -> Director escolhe alguém sozinho
```

`0` ou valor não definido nunca deveria ser usado pra desligar por completo
nesta v1 — não é um requisito pedido, então não construir esse caminho
(YAGNI). Default de 8.0s: rápido o bastante pra parecer vivo, devagar o
bastante pra não atropelar `turn_delay_seconds` (0.8-1s) + geração do LLM.

**Fora de escopo:** limite de duração total da sessão (`max_duration`) — o
pedido foi sobre continuidade, não sobre um teto de tempo novo; `max_posts`
já cobre o teto. Não construir agora.

## Parte 2 — Living Stage (visual)

**Novo campo em `Post`** (`core/events.py`): `beat: str | None = None`.
Preenchido pelo `Agent._speak` com o `beat` recebido (já existe como
parâmetro) — carrega a informação junto da fala, sem precisar casar eventos
depois.

**Novo evento** (`core/events.py`): `EmotionChanged` — snapshot do humor de
todos os agentes, publicado pelo Director sempre que aplica deltas
(`_plan_and_dispatch`, junto da publicação de `SpeakerChosen`).

```python
@dataclass(frozen=True)
class EmotionChanged:
    states: dict[str, dict[str, float]]  # nome -> {patience, confidence, annoyance, interest}
    total_delta: float = 0.0             # soma de abs(delta) aplicada neste ciclo (0 = sem mudança real)
```

**Widgets novos** (`tui/widgets.py`):
- `mood_bars(state) -> Text`: 4 barrinhas coloridas (verde <34, amarelo
  34-66, vermelho >=67 — mesmos limiares de `emotion._label`, mas em barra
  em vez de texto).
- `BEAT_EMOJI: dict[str, str]` — challenge💢 concede🤝 ask_question❓ joke😂
  tell_story📖 change_subject🔥 support👍.
- `format_post` passa a colar o emoji do `post.beat` (se houver) ao lado do
  nome do autor.
- `format_thinking` ganha `style="dim italic blink"` (efeito nativo do
  terminal, sem precisar de CSS/keyframe).

**Layout novo** (`tui/app.py`):
- Container horizontal no topo (acima do `RichLog`) com um `Static` por
  agente (card: nome + `mood_bars`), mais um `Static` de "tensão do grupo"
  (média de `annoyance` de todos, rótulo calmo/tenso/pegando fogo).
- `AgoraApp.consume_bus` trata `EmotionChanged`: atualiza os `Static`s dos
  cards e o card de tensão.
- Cards nascem com a linha de base (`BASELINE` de `emotion.py`) antes do
  primeiro `EmotionChanged` chegar.

**Export de momento marcante:**
- `AgoraApp` rastreia `self._highlight: Post | None` e
  `self._highlight_score: float`; toda vez que um `EmotionChanged` chega
  logo após um `Post`, calcula a soma de `abs(delta)` aplicada naquele ciclo
  (Director expõe isso — ver abaixo) e, se for a maior já vista na sessão,
  guarda o post correspondente como `_highlight`.
- Pra isso, `Director._plan_and_dispatch` inclui a magnitude total no
  próprio `EmotionChanged` (campo `total_delta: float`), calculada a partir
  de `deltas` antes de aplicar — mais simples que a TUI tentar recalcular.
- Novo binding `ctrl+h` → `action_export_highlight`: rola o `RichLog` até a
  linha do `_highlight` (se existir; senão avisa "sem momento marcante
  ainda") e chama `self.save_screenshot()` (nativo do Textual, gera `.svg`
  no diretório atual) — mesmo padrão de aviso do `action_export_transcript`
  já existente.

## Parte 3 — YAML de exemplo novo

Novo arquivo `discussion.viral.yaml` (não sobrescreve o `discussion.example.yaml`
citado no README — este é um segundo exemplo, mais "pronto pra rodar
sozinho"): tópico fixo, provocador o bastante pra gerar debate real sem
o humano precisar cutucar (ex.: "Pizza com abacaxi é uma ofensa culinária ou
só preconceito?" ou similar, tom leve), 4 personas bem opostas entre si
(perfil similar ao `discussion.local.yaml` mas com vozes/personas
diferentes, pensado pra brilhar sem intervenção humana), `autonomous_interval_seconds`
mais curto (ex. 6s) e `max_posts` mais alto (ex. 200) já que a ideia é
rodar por conta própria por mais tempo.

## Testes

Projeto não usa pytest (removido de propósito). Verificação é manual, com
`ollama` real: rodar `discussion.viral.yaml`, confirmar que (a) sem digitar
nada, os agentes continuam conversando sozinhos após o intervalo autônomo;
(b) cards de humor e tensão atualizam; (c) emoji de beat aparece nas falas;
(d) `Ctrl+H` gera um `.svg` sem erro.
