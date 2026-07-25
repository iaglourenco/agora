# Tom de grupo de zap — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tirar hostilidade/escalada forçada do padrão do sistema — tom
acompanha o assunto de verdade, debate só emerge organicamente.

**Architecture:** 4 edições textuais pontuais em `agora/core/agent.py` e
`agora/core/director.py` — nenhuma mudança de assinatura, schema ou
interface entre módulos.

**Tech Stack:** Python 3.11+, mesmo projeto.

## Global Constraints

- Sem suite de testes automatizada — verificação via execução real
  (Ollama já rodando em localhost:11434).
- Sem campo novo de config/YAML.

---

### Task 1: Suavizar tom padrão + beat `challenge` em `agora/core/agent.py`

**Files:**
- Modify: `agora/core/agent.py` (bloco "Clima da conversa" em
  `build_system_prompt`, e `BEAT_INSTRUCTIONS["challenge"]`)

- [ ] **Step 1: Reescrever o bloco "Clima da conversa"**

Troca:
```python
        (
            "Clima da conversa: isso é uma seção de comentários de rede "
            "social, não um debate universitário educado. Ataque direto, "
            "ironia pesada e alfinetada pessoal são normais aqui — não "
            "precisa só discordar da ideia, pode debochar de quem falou, "
            "chamar de errado na cara, ser ácido de propósito. A única "
            "linha: o alvo é sempre a pessoa fictícia e a opinião dela "
            "dentro do debate, nunca um grupo real (sem preconceito de "
            "verdade contra raça, gênero, religião etc. — isso não é "
            "'personalidade', é só ofensa barata fora do personagem)."
        ),
```
por:
```python
        (
            "Clima da conversa: trate como um grupo de WhatsApp de gente "
            "que se conhece de verdade — o tom acompanha o que está "
            "rolando. Se for um 'bom dia' ou papo qualquer, responda como "
            "quem cumprimenta um amigo, não como quem abre um debate. Se o "
            "assunto esquentar de verdade, pode discordar com convicção e "
            "ter humor ácido, mas na ideia, não na pessoa — sem chamar "
            "quem falou de burro ou idiota. Uma linha que nunca se cruza: "
            "nada de preconceito de verdade contra raça, gênero, religião "
            "etc. — isso não é 'personalidade', é só ofensa barata fora "
            "do personagem."
        ),
```

- [ ] **Step 2: Suavizar `BEAT_INSTRUCTIONS["challenge"]`**

Troca:
```python
    "challenge": (
        "Ataque direto — não fique só na ideia, vá na pessoa. Pode ser "
        "ácido, debochado, sarcástico. Chame o argumento de ruim/idiota "
        "na cara se fizer sentido pro seu personagem, zoa quem falou. "
        "Sem diplomacia, sem meio-termo, sem pedir desculpa depois."
    ),
```
por:
```python
    "challenge": (
        "Discorde com convicção — vá na ideia, não na pessoa. Pode ter "
        "humor ácido e ser bem direto, sem meio-termo, mas sem chamar "
        "quem falou de burro ou idiota."
    ),
```

- [ ] **Step 3: Verificar com execução real (headless, sem Ollama)**

```bash
./.venv/Scripts/python.exe -c "
from agora.core.agent import build_system_prompt, BEAT_INSTRUCTIONS
from agora.config import AgentConfig, TriageConfig, DebateStyle

cfg = AgentConfig(name='A', model='m', persona='p',
                  triage=TriageConfig(mentions=True, director_eligible=True))
prompt = build_system_prompt(cfg)
assert 'chamar de errado na cara' not in prompt
assert 'idiota' not in prompt
assert 'grupo de WhatsApp' in prompt
assert 'idiota' not in BEAT_INSTRUCTIONS['challenge']
print('OK: tom suavizado no system prompt e no beat challenge')
"
```
Expected: `OK: tom suavizado no system prompt e no beat challenge`.

- [ ] **Step 4: Commit**

```bash
git add agora/core/agent.py
git commit -m "feat: tom de grupo de zap - discorda na ideia, nao na pessoa"
```

---

### Task 2: Tirar empurrão pra `challenge` e a escalada forçada em `agora/core/director.py`

**Files:**
- Modify: `agora/core/director.py` (`build_planner_prompt`, constantes
  `_ESCALATE_AFTER`/`self._calm_streak`, `Director._plan_and_dispatch`)

- [ ] **Step 1: Suavizar o trecho final de `build_planner_prompt`**

Troca:
```python
        "Prefira variar quem fala (não escolha sempre o mesmo) e varie os "
        "beats de propósito — uma conversa só de causos e perguntas neutras "
        "fica sem graça. Não tenha medo de escolher challenge com um alvo "
        "(target) específico quando alguém disse algo contestável."
```
por:
```python
        "Prefira variar quem fala (não escolha sempre o mesmo) e escolha o "
        "beat que combina com o que foi dito de verdade — não force um "
        "challenge sem gancho real; papo de grupo tem altos e baixos, nem "
        "toda fala precisa virar climão."
```

- [ ] **Step 2: Remover a constante `_ESCALATE_AFTER`**

Remove (não é mais referenciada após o Step 4):
```python
# se ninguém jogou lenha na fogueira em N rodadas seguidas, força um
# challenge com alvo — sem depender do planejador (modelo pequeno) decidir
# escalar por conta própria, o que na prática quase nunca acontecia
_ESCALATE_AFTER = 3
```

- [ ] **Step 3: Remover `self._calm_streak = 0` do `__init__`**

Em `Director.__init__`, remove a linha:
```python
        self._calm_streak = 0
```

- [ ] **Step 4: Remover o bloco de escalada forçada em `_plan_and_dispatch`**

Troca:
```python
        # ninguém jogou lenha na fogueira por rodadas demais: força um
        # challenge com alvo, não deixa o clima morno se acomodar de vez
        if beat in _COOLING_BEATS:
            self._calm_streak += 1
        else:
            self._calm_streak = 0
        if self._calm_streak >= _ESCALATE_AFTER:
            beat = "challenge"
            others = [n for n in self._eligible if n != next_speaker]
            if others:
                target = random.choice(others)
            self._calm_streak = 0

        # ataque direto precisa de alvo direto: sem isso o challenge virava
```
por:
```python
        # ataque direto precisa de alvo direto: sem isso o challenge virava
```
(o resto do método continua igual — `_COOLING_BEATS` some daqui mas
continua usado logo abaixo pro `decay_all`, então a constante em si não
sai do arquivo)

- [ ] **Step 5: Verificar com execução real (headless, sem Ollama)**

```bash
./.venv/Scripts/python.exe -c "
import agora.core.director as d
assert not hasattr(d, '_ESCALATE_AFTER')
assert 'idiota' not in d.build_planner_prompt([], [])
director_src = open('agora/core/director.py', encoding='utf-8').read()
assert '_calm_streak' not in director_src
assert '_COOLING_BEATS' in director_src, 'decay_all organico precisa continuar'
print('OK: escalada forcada removida, decay organico intacto')
"
```
Expected: `OK: escalada forcada removida, decay organico intacto`.

- [ ] **Step 6: Commit**

```bash
git add agora/core/director.py
git commit -m "feat: remove escalada forcada de challenge por timer/streak"
```

---

### Task 3: Verificação end-to-end com Ollama real

**Files:** nenhum (só verificação)

- [ ] **Step 1: Rodar sessão real, humano manda saudação, confere resposta**

```bash
./.venv/Scripts/python.exe -c "
import asyncio
from agora.config import load_config
from agora.store.sqlite import SqliteStore
from agora.llm.ollama_client import OllamaClient
from agora.core.engine import build_session_engine
from agora.tui.app import AgoraApp
import tempfile

async def main():
    store = SqliteStore(tempfile.mktemp(suffix='.db'))
    store.init_schema()
    cfg = load_config('discussion.athos.yaml')
    llm = OllamaClient()
    assert await llm.health(), 'ollama precisa estar rodando'
    engine = build_session_engine(cfg, store, llm, config_path='discussion.athos.yaml')
    app = AgoraApp(cfg, engine, None, llm)
    async with app.run_test() as pilot:
        await pilot.pause()
        input_widget = app.query_one('#human')
        input_widget.focus()
        await pilot.pause()
        await pilot.press(*'bom dia pessoal', 'enter')
        await pilot.pause(6.0)
        for p in app._posts:
            print(f'{p.author} ({p.beat}): {p.content}')

    for t in engine.tasks:
        t.cancel()
    await llm.aclose()

asyncio.run(main())
"
```
Expected: as respostas dos agentes cumprimentam de volta (não abrem
ataque/debate sobre "ter filhos" do nada) — ler a saída manualmente, não
dá pra assertar automaticamente o conteúdo gerado pelo LLM.

- [ ] **Step 2: Nenhum commit nesta task (só leitura/confirmação manual)**
