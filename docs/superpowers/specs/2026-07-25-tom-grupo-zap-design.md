# Tom de "grupo de zap" em vez de debate forçado

## Contexto

Testando de verdade (mensagem inicial tipo "bom dia"), o sistema tratava
qualquer fala como gancho de debate: o system prompt de todo agente manda
"atacar direto, chamar o argumento de idiota na cara" como comportamento
padrão, e o `Director` força um beat `challenge` com alvo aleatório a cada 3
rodadas "calmas" (`_ESCALATE_AFTER`), mesmo sem nenhum desentendimento real
em curso. Resultado: uma saudação vira pretexto pra hostilidade fabricada.

## Objetivo

Sem adicionar campo novo de config (decisão: trocar o padrão, não fazer
toggle) — o tom passa a acompanhar o que está de fato sendo dito: saudação
puxa saudação, papo leve fica leve, e debate/discordância só aparece quando
o assunto ou a persona levam pra lá organicamente (via escolha do
planejador ou do próprio conteúdo), nunca por timer/streak forçado.

## Mudanças

1. **`agora/core/agent.py` — `build_system_prompt`, bloco "Clima da
   conversa"**: para de mandar hostilidade como padrão. Novo texto: tom
   acompanha o assunto (saudação → responde como amigo cumprimentando,
   não abre debate); discordância real pode ser direta/ácida, mas na
   ideia, nunca na pessoa (sem "chamar de burro/idiota"). Mantém intocada
   a linha de preconceito real (raça/gênero/religião etc.).

2. **`agora/core/agent.py` — `BEAT_INSTRUCTIONS["challenge"]`**: suaviza de
   "ataque a pessoa, chame de idiota, sem diplomacia" para "discorda com
   convicção, na ideia não na pessoa, humor ácido ok, sem xingar". Vale
   tanto quando o beat vem do planejador quanto (não mais aplicável,
   ver item 4) forçado.

3. **`agora/core/director.py` — `build_planner_prompt`**: tira o trecho que
   empurra explicitamente pra escolher `challenge` ("não tenha medo de
   escolher challenge... alguém disse algo contestável"). Novo texto: o
   beat deve combinar com o que foi dito de fato, sem forçar climão sem
   gancho real.

4. **`agora/core/director.py` — `Director._plan_and_dispatch`**: remove o
   mecanismo de escalada forçada (`_ESCALATE_AFTER`, `self._calm_streak`)
   que hoje troca o beat escolhido pelo planejador por `challenge` com alvo
   aleatório depois de 3 rodadas seguidas de beats "calmos". `_COOLING_BEATS`
   continua existindo e sendo usado só pra decidir quando o humor relaxa de
   volta à baseline (`decay_all`) — isso é reação emocional a um beat calmo
   real, não fabricação de conflito, então fica.

## Fora de escopo

- Nenhuma mudança em `config.py`/schema YAML — decisão explícita de não ter
  toggle "debate vs chat".
- Não mexe nos YAML de exemplo (`discussion.athos.yaml`,
  `discussion.gemini.yaml`) — são do usuário, em edição própria.
- Não mexe em `EmotionStore`/`emotion.py` — sem lógica de agressão
  hardcoded ali, não precisa de mudança.
- Não mexe no restante do `build_system_prompt` (identidade, regra de
  primeira pessoa, estilo de fala) nem nos outros `BEAT_INSTRUCTIONS`.

## Verificação

Sem suite de testes automatizada (convenção do projeto). Verificação:
rodar `discussion.athos.yaml` de verdade com Ollama, humano manda "bom dia"
como primeira mensagem, confirma que a resposta é uma saudação normal (não
um ataque/debate) e que depois de várias rodadas calmas o sistema não força
mais `challenge`/alvo aleatório sozinho.
