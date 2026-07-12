# Ágora — Design

**Data:** 2026-07-12
**Status:** Aprovado (aguardando review do spec)

## Resumo

Ágora é uma ferramenta 100% local onde N agentes de IA discutem um assunto de forma
**event-driven / reativa**. Cada agente tem persona, modelo (ollama) e voz (TTS Piper)
próprios. O usuário acompanha a discussão ao vivo numa **TUI** (Textual), pode pausar,
injetar mensagens e encerrar. Toda a discussão é persistida em SQLite e é retomável.

## Objetivos

- Discussão multiagente **assíncrona e reativa** — agentes falam quando são mencionados
  ou quando o assunto os interessa, não em turnos rígidos.
- **100% local**: LLM via ollama, TTS via Piper. Sem rede externa.
- Cada agente com **voz própria** (TTS), áudio tocado em ordem enquanto o texto aparece
  em tempo real.
- **Humano como participante ativo**: o usuário conversa no fórum como mais um membro;
  seus posts entram no bus e os agentes reagem/mencionam/respondem a ele.
- Controle humano: pausar, encerrar; redes de segurança contra loop infinito.
- Persistência completa e retomável.

## Não-objetivos (YAGNI)

- Sem UI web, sem servidor remoto, sem multiusuário.
- Sem clonagem de voz / XTTS no MVP (backend TTS é plugável, mas o padrão é Piper).
- Sem moderador de consenso automático (encerramento é manual + heurístico).
- Sem multiprocess/threads — tudo em um processo asyncio.

## Decisões

| Tema | Decisão |
|------|---------|
| Modelo de concorrência | Assíncrono **event-driven/reativo** |
| Interface | **TUI ao vivo** (Textual) |
| Stack | **Python + Textual + asyncio** |
| Definição de agentes | **YAML**: persona + modelo + voz + regras |
| Gatilho reativo | **Menção explícita OU triagem barata por LLM** ("quer/não") |
| Encerramento | **Manual + quiescence (N ciclos sem post) + teto de posts** |
| Persistência | **SQLite** (retomável) |
| TTS | **Piper** (padrão), backend plugável via interface `TTSEngine` |

## Arquitetura

Tudo em **um processo asyncio**. Textual já roda sobre asyncio, então o encaixe natural
é: um **event bus** asyncio no centro, e cada participante (agente, persistência, TTS, UI)
como task/assinante independente. Sem threads (GIL + complexidade de sync com Textual),
sem multiprocess (IPC desnecessário para uso local).

```
Event bus (asyncio; uma Queue por assinante)
   ├─ Post novo publicado no bus
   ├─ cada Agent task recebe o evento
   │     ├─ triagem barata: mencionado? OU LLM "isso te interessa? quer/não"
   │     └─ se sim: gera post completo (stream) -> publica novo evento
   ├─ Persistence task: grava cada evento no SQLite
   ├─ TTS player: enfileira fala do post (áudio serial)
   └─ TUI: assina o bus, renderiza a thread ao vivo
```

**Anti-loop:** um agente não reage ao próprio post; debounce para evitar tempestade de
reações simultâneas; teto de posts concorrentes em geração.

### Fronteiras (isolamento)

- `bus` não conhece ollama, TTS nem UI — só transporta eventos.
- `agent` não conhece a UI.
- `tts` e `store` são assinantes puros do bus.
- Trocar Piper -> Coqui = só implementar novo `TTSEngine`.
- Trocar TUI = só um novo assinante do bus.

## Componentes

```
agora/
├─ core/
│  ├─ bus.py          # EventBus: publish/subscribe, asyncio.Queue por assinante
│  ├─ events.py       # dataclasses: Post, AgentJoined, DiscussionEnded, ...
│  ├─ agent.py        # Agent task: assina bus, triagem, gera post via ollama
│  ├─ triage.py       # decide reagir: menção OU LLM quer/não (barato)
│  └─ session.py      # orquestra: cria agentes, quiescence, max-rounds, stop
├─ llm/
│  └─ ollama_client.py  # wrapper async (httpx), stream de tokens
├─ tts/
│  ├─ base.py         # interface TTSEngine (synth(text, voice) -> audio)
│  ├─ piper.py        # backend Piper
│  └─ player.py       # fila de áudio serial (asyncio.Queue), mute/skip
├─ store/
│  └─ sqlite.py       # persiste eventos, retoma sessão
├─ tui/
│  ├─ app.py          # Textual App: thread ao vivo, painel de agentes, controles
│  └─ widgets.py
├─ config.py          # carrega/valida agents.yaml + topic
└─ __main__.py        # entrada CLI: agora run discussion.yaml
```

## Fluxo de dados

1. `session` publica `Post(topic)` inicial no bus.
2. Cada `Agent` recebe -> `triage` -> se reage, chama `ollama_client` (stream) ->
   publica `Post(author, text)`.
3. `store` grava todo evento; `tui` renderiza; `tts.player` enfileira a fala do post.
4. `session` observa quiescence (N ciclos sem post) / teto -> publica `DiscussionEnded`.

## Configuração (exemplo)

```yaml
topic: "Energia nuclear deve ser expandida no Brasil?"

human:
  name: Iago            # nome exibido; agentes podem mencionar/responder
  persona: "Moderador humano, faz perguntas e provoca o debate."  # opcional, ajuda os agentes

limits:
  max_posts: 60          # teto duro de posts na sessão
  quiescence_cycles: 3   # encerra após N ciclos sem ninguém postar
  max_concurrent_gen: 3  # posts sendo gerados ao mesmo tempo

agents:
  - name: Sofia
    model: llama3.1
    persona: "Física nuclear, cética, foca em segurança e custos."
    voice:
      engine: piper
      model: pt_BR-faber-medium
    triage:
      mentions: true       # reage se citada pelo nome
      llm_relevance: true  # + triagem barata por LLM

  - name: Caio
    model: llama3.1
    persona: "Economista otimista, foca em crescimento e energia barata."
    voice:
      engine: piper
      model: pt_BR-edresson-low
    triage:
      mentions: true
      llm_relevance: true
```

## Schema SQLite

```sql
sessions(id, topic, created_at, ended_at, status)
agents(id, session_id, name, persona, model, voice_engine, voice_model)
posts(id, session_id, agent_id, author_name, content, created_at, in_reply_to)
  -- agent_id NULL = post do humano; author_name sempre preenchido para exibição
events(id, session_id, type, payload_json, created_at)  -- trilha completa, retomável
```

## TTS (Piper)

- Padrão **Piper**: neural, rápido, roda bem em CPU — deixa a GPU livre para o ollama,
  que é o gargalo real numa discussão multiagente ao vivo.
- Voz por agente = mapear agente -> arquivo `.onnx` do Piper.
- **Fila de reprodução serial** (`asyncio.Queue`): posts podem ser gerados de forma
  concorrente, mas as falas tocam uma de cada vez, em ordem. Texto aparece na hora.
- Controles na TUI: mute global, skip da fala atual.
- Interface `TTSEngine` plugável: Coqui/XTTS pode ser adicionado depois como backend
  opcional (aceita latência maior e disputa de GPU).

## Controle do usuário (TUI)

- Acompanhar a thread ao vivo com identificação por agente.
- **Participar ativamente**: caixa de input sempre disponível; ao enviar, o texto vira um
  `Post` do humano no bus e os agentes o processam na triagem (podem mencionar/responder).
- Pausar / retomar a discussão.
- Encerrar manualmente a qualquer momento.
- Mute / skip de áudio.

O humano é modelado como um participante do bus (autor especial, sem geração por LLM e
sem TTS por padrão). Menção ao humano pelo nome dispara a triagem por menção dos agentes,
igual a qualquer participante.

## Tratamento de erros

- ollama indisponível ou modelo ausente: falha clara na inicialização (checagem prévia).
- Falha na geração de um agente: registra evento de erro, agente pula o turno, discussão
  continua.
- Falha no TTS (voz ausente / Piper indisponível): degrada para modo silencioso, avisa
  na TUI, texto segue normal.
- Crash: como cada evento é persistido, a sessão é retomável a partir do SQLite.

## Testes

- `bus`: pub/sub, isolamento entre assinantes, ordem de entrega.
- `triage`: menção detectada; decisão de relevância mockando o LLM.
- `session`: quiescence e teto de posts disparam encerramento; anti-loop (não reage ao
  próprio post).
- `ollama_client` e `tts`: mockados nos testes de unidade; um teste de integração opcional
  atrás de flag para ollama/Piper reais.
- `store`: grava e retoma uma sessão a partir dos eventos.
