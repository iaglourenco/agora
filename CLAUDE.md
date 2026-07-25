# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## O que é

Ágora: discussão multiagente 100% local. N agentes de IA (via **ollama**) debatem um assunto YAML-configurado, event-driven, tom de "grupo de zap" (não debate formal). Humano participa pela TUI (Textual).

## Comandos

```bash
# instalar (venv já existe em .venv)
.venv/Scripts/python -m pip install -e ".[dev]"

# rodar uma discussão
.venv/Scripts/python -m agora run personas.yaml

# retomar sessão salva
.venv/Scripts/python -m agora run --resume            # última sessão do --db
.venv/Scripts/python -m agora run --resume 3           # sessão id 3
.venv/Scripts/python -m agora run outro.yaml --resume  # troca o YAML da sessão retomada
```

Requer `ollama` rodando local em `http://localhost:11434` (`agora run` faz `ollama pull` de qualquer modelo do YAML que ainda não exista).

**Sem suíte de testes** — diretório `tests/` foi removido de propósito (ver `pyproject.toml` `testpaths`, que ainda aponta pra ele). Verificação é feita rodando de verdade contra o ollama, não pytest.

## Arquitetura

Pipeline event-driven em cima de um `EventBus` (`agora/core/bus.py`) — pub/sub simples com uma `asyncio.Queue` por assinante. Todo componente (`Agent`, `Director`, `Session.monitor`, a TUI) assina a mesma fila de eventos e reage de forma independente; não há chamadas diretas entre eles.

Tipos de evento (`agora/core/events.py`): `Post`, `SpeakerChosen`, `AgentThinking`, `EmotionChanged`, `ErrorEvent`, `DiscussionEnded`.

Fluxo de um turno:
1. Humano ou `Director` produz um `Post`, ou o `Director` decide quem fala publicando `SpeakerChosen` (nome do agente + `beat` + alvo opcional).
2. Cada `Agent` (`agora/core/agent.py`) escuta o bus; se `SpeakerChosen` é dirigido a ele, monta um prompt (histórico + humor + notas privadas + instrução do beat) e chama o `OllamaClient` pra gerar a fala, publicando um novo `Post`.
3. `Director` (`agora/core/director.py`) decide o próximo `SpeakerChosen` via LLM (`build_planner_prompt`) exceto em casos determinísticos que pulam o planejador: menção direta do humano a um agente, conversa "focada" 1:1 em andamento, ou comando de silêncio (`_STOP_STEMS`). Também aplica deltas de humor (`EmotionChanged`) e decide o `beat` (challenge/concede/ask_question/joke/tell_story/change_subject/support).
4. `EmotionStore` (`agora/core/emotion.py`) guarda humor por agente (patience/confidence/annoyance/interest), central ao `Director` porque ele pode alterar o humor de quem não está falando neste turno.
5. `Session` (`agora/core/session.py`) só numera posts (`seq`), grava eventos no store, e encerra a discussão (`max_posts`/`quiescência`/manual).
6. `SessionEngine` (`agora/core/engine.py`) é a montagem de tudo isso por sessão: bus, `Session`, agentes e `Director`, cada um rodando como uma `asyncio.Task`. `store` e `llm` são compartilhados entre sessões (Ctrl+N só recria bus/sessão/agentes/diretor); `build_session_engine` é a factory.

Camadas auxiliares:
- `agora/config.py`: parsing/validação do YAML de discussão (`DiscussionConfig` e dataclasses aninhadas — `AgentConfig`, `Limits`, `SocialConfig`, `DirectorConfig`).
- `agora/core/triage.py`: `is_mentioned` — detecta menção a um agente por nome/último token via regex, usado tanto pelo `Agent` (fast-path de resposta direta) quanto pelo `Director` (foco 1:1).
- `agora/llm/ollama_client.py`: wrapper fino sobre a API REST do ollama (`/api/generate`, `/api/pull`, `/api/tags`); `generate_json` força `format: json` pro planejador do Director.
- `agora/store/sqlite.py`: persistência (sessions/agents/posts/events/persona_memory). `persona_memory` é o "pensamento privado" que cada agente escreve sobre si mesmo após falar — persiste entre sessões, chaveado só pelo nome (sobrevive a troca de YAML), nunca aparece na tela.
- `agora/tui/app.py` + `widgets.py` + `autocomplete.py`: TUI Textual — thread de posts, barra de humor por agente, autocomplete de `@menção`/`#reply`, export de transcript/recap em Markdown, "momento marcante" (screenshot do maior `EmotionChanged.total_delta` da sessão).

## Convenções específicas do projeto

- Prompts e strings de UI são em **português brasileiro** — mantenha esse idioma em qualquer texto voltado ao agente/humano (system prompts, mensagens de erro de config, etc.), mesmo que o código e comentários fiquem em português também (é o padrão já usado no repo).
- Tom de conversa é intencionalmente "grupo de zap", não debate formal — ver `BEAT_INSTRUCTIONS` e o system prompt em `agora/core/agent.py:build_system_prompt`. Mudanças em prompts devem preservar esse tom (discordar na ideia, não na pessoa; frases curtas; sem parágrafos/listas/conclusões formais).
- Vários comportamentos em `agent.py`/`director.py` têm comentários explicando um achado empírico revisando históricos reais de sessão (ex.: `_REPEAT_THRESHOLD`, `_COOLING_BEATS`, forçar `target` em `challenge`). Não remova esse tipo de heurística sem entender o motivo documentado no comentário — foram ajustes calibrados contra comportamento observado de modelos pequenos (llama3.x via ollama), não preferência estética.
- YAML de discussão de exemplo: `personas.yaml` (na raiz). Campos obrigatórios e defaults estão documentados em `agora/config.py`.
