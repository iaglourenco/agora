import asyncio
import difflib
import random
from collections import deque
from agora.config import SocialConfig
from agora.core.bus import EventBus
from agora.core.events import Post, DiscussionEnded, ErrorEvent, AgentThinking, SpeakerChosen
from agora.core.triage import is_mentioned

# achado revisando históricos reais: sem isto, o modelo às vezes gera uma
# resposta praticamente idêntica a algo já dito (por ele mesmo ou por outro
# agente) — a instrução no prompt sozinha não é confiável o bastante pra
# um modelo pequeno seguir.
_REPEAT_THRESHOLD = 0.72


def _is_similar(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() >= _REPEAT_THRESHOLD

BEAT_INSTRUCTIONS = {
    "challenge": (
        "Discorde com convicção — vá na ideia, não na pessoa. Pode ter "
        "humor ácido e ser bem direto, sem meio-termo, mas sem chamar "
        "quem falou de burro ou idiota."
    ),
    "concede": "Reconheça que o outro lado tem razão nesse ponto.",
    "ask_question": (
        "Faça uma pergunta provocadora, que cutuque um ponto fraco ou "
        "contradição — não uma pergunta neutra de curiosidade."
    ),
    "joke": "Responda com humor, sem perder a linha do debate.",
    "tell_story": "Conte um causo ou experiência pessoal relacionado.",
    "change_subject": "Puxe a conversa de volta pro tema principal.",
    "support": "Concorde e complemente com um exemplo ou argumento novo.",
}


def build_system_prompt(cfg, rules=(), social=None) -> str:
    """Combina identidade + persona + debate_style (do AgentConfig) + regras
    globais do debate + comportamento social num único system prompt."""
    parts = [
        f"Você é {cfg.name}. {cfg.persona}",
        (
            f"Regra fixa: você é só {cfg.name}, ninguém mais. Fale sempre em "
            "primeira pessoa, na sua própria voz. Nunca escreva falas de outras "
            "pessoas, nunca invente participantes que não existem neste grupo, "
            "nunca escreva um nome seguido de dois-pontos (isso não é um "
            "roteiro, é uma conversa real) e nunca se dirija a si mesmo pelo "
            "seu próprio nome.\n"
            f"Errado (nunca faça isso): \"Acho que {cfg.name} quer dizer que...\" "
            "— isso é falar de si mesmo na terceira pessoa, como se fosse outra "
            "pessoa. Certo: \"Eu acho que quero dizer que...\" — sempre em "
            "primeira pessoa (eu, na minha opinião)."
        ),
        (
            "Estilo de fala: isso é uma conversa falada em grupo (tipo "
            "WhatsApp), não um texto formal. Responda em 1 a 3 frases curtas. "
            "Nunca escreva parágrafos longos, listas ou conclusões tipo 'em "
            "suma'/'portanto'. Fale como gente fala de verdade, com a sua "
            "personalidade."
        ),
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
    ]

    style = cfg.debate_style
    if style.goals:
        goals = "\n".join(f"- {g}" for g in style.goals)
        parts.append(f"Seus objetivos no debate:\n{goals}")
    if style.weaknesses:
        weaknesses = "\n".join(f"- {w}" for w in style.weaknesses)
        parts.append(
            f"Seus pontos fracos (podem aparecer na sua fala):\n{weaknesses}"
        )

    if rules:
        rules_text = "\n".join(f"- {r}" for r in rules)
        parts.append(f"Regras do debate:\n{rules_text}")

    social = social or SocialConfig()
    social_lines = []
    if social.avoid_repeating_self:
        social_lines.append(
            "Evite repetir argumentos que você mesmo já usou antes."
        )
    if social.acknowledge_previous_arguments:
        social_lines.append(
            "Reconheça o que os outros participantes já disseram antes de continuar."
        )
    if social.concede_good_points:
        social_lines.append(
            "Se alguém apresentar um argumento bom, reconheça o ponto mesmo "
            "que você discorde no geral."
        )
    if social_lines:
        parts.append("Comportamento social:\n" + "\n".join(f"- {l}" for l in social_lines))

    return "\n\n".join(parts)


class Agent:
    def __init__(
        self,
        cfg,
        agent_id: int,
        bus: EventBus,
        llm,
        seq_counter,
        speaking_lock=None,
        turn_delay: float = 0.0,
        turn_jitter: float = 0.0,
        rules=(),
        social=None,
        emotion_store=None,
        stop_names=(),
        seed_history=(),
        initial_notes=None,
        save_notes=None,
    ) -> None:
        self._cfg = cfg
        self._id = agent_id
        self._bus = bus
        self._llm = llm
        self._next_seq = seq_counter
        # trava compartilhada: só um agente fala por vez (sensação de conversa)
        self._lock = speaking_lock or asyncio.Lock()
        self._turn_delay = turn_delay
        self._turn_jitter = turn_jitter
        self._social = social or SocialConfig()
        self._system = build_system_prompt(cfg, rules, self._social)
        self._emotion = emotion_store
        # corta a geração assim que o modelo tenta "continuar o roteiro"
        # escrevendo a fala de outra pessoa (ex.: "\nSofia:")
        self._stop = [f"\n{n}:" for n in stop_names] or None
        # mesma lista, reaproveitada pra lembrar o modelo de quem é real
        # nesta conversa (achado real: modelo pequeno já inventou "Mariana",
        # ninguém com esse nome existia no elenco)
        self._roster = list(stop_names)
        # memória: últimos N posts da conversa (inclui os do próprio agente).
        # `seed_history` pré-popula ao retomar sessão — extend respeita o
        # maxlen, então só os últimos N de fato ficam guardados.
        self._history: deque[Post] = deque(maxlen=self._social.remember_last)
        self._history.extend(seed_history)
        # pensamento privado que o próprio agente escreve sobre si mesmo —
        # persiste entre sessões (chaveado por nome no store), nunca aparece
        # na tela/export. Atualiza em background após cada fala (ver _speak).
        self._notes = initial_notes
        self._save_notes = save_notes
        self._bg_tasks: set[asyncio.Task] = set()

    async def run(self) -> None:
        q = self._bus.subscribe()
        try:
            while True:
                ev = await q.get()
                if isinstance(ev, DiscussionEnded):
                    break

                if isinstance(ev, Post):
                    self._history.append(ev)
                    if ev.author == self._cfg.name:
                        continue  # não reage ao próprio post
                    if (self._cfg.triage.mentions and ev.agent_id is None
                            and is_mentioned(self._cfg.name, ev.content)):
                        # menção direta do humano: responde na hora, sem Diretor.
                        # directed=True: o Diretor não deve transformar isso
                        # numa cascata de outros agentes respondendo também.
                        # new_argument_required=True: sem isso, respostas
                        # focadas (fora do planejador) nunca viam o lembrete
                        # "você já disse X" e o agente repetia a mesma frase
                        # várias vezes numa conversa 1:1 longa.
                        await self._speak(ev, beat=None, target=None,
                                         new_argument_required=True, directed=True)
                    continue

                if isinstance(ev, SpeakerChosen):
                    if ev.agent_name != self._cfg.name:
                        continue
                    trigger = next(
                        (p for p in reversed(self._history) if p.seq == ev.in_reply_to),
                        None,
                    )
                    if trigger is None:
                        trigger = self._history[-1] if self._history else None
                    if trigger is None:
                        continue
                    await self._speak(trigger, beat=ev.beat, target=ev.target,
                                     new_argument_required=ev.new_argument_required,
                                     directed=ev.directed)
        finally:
            self._bus.unsubscribe(q)

    def _build_prompt(self, ev: Post, beat: str | None, target: str | None,
                      new_argument_required: bool) -> str:
        if self._history:
            transcript = "\n".join(f"{p.author}: {p.content}" for p in self._history)
        else:
            transcript = f'{ev.author}: "{ev.content}"'

        lines = [
            f"Participantes reais desta conversa: {', '.join(self._roster)}. "
            "Não existe mais ninguém — nunca fale com ou sobre alguém fora "
            "dessa lista.",
            "Histórico recente da conversa em grupo (é só contexto — sua "
            f"resposta deve ser somente a SUA fala, não continue esse formato):"
            f"\n{transcript}",
        ]

        if self._emotion is not None:
            lines.append(self._emotion.describe(self._cfg.name))

        if self._notes:
            lines.append(
                f"Seu pensamento privado (só seu, ninguém mais vê isso):\n{self._notes}"
            )

        lines.append(
            f'Mensagem específica que você precisa responder agora — de '
            f'{ev.author}: "{ev.content}"\n'
            "Responda A ESSA MENSAGEM especificamente, mesmo que o histórico "
            "acima já tenha coisas mais recentes de outras pessoas (o "
            "histórico é só pra contexto; o que importa é responder a essa "
            "mensagem). De forma breve, só com a sua fala (sem escrever seu "
            "nome antes, sem aspas). O assunto da conversa pode mudar a "
            "qualquer momento, e se mudou, siga o assunto novo mesmo que "
            "fuja dos seus objetivos de debate ou do tema anterior."
        )

        if beat and beat in BEAT_INSTRUCTIONS:
            instruction = BEAT_INSTRUCTIONS[beat]
            if target:
                instruction += f" (dirija-se a {target})"
            lines.append(f"Nesta resposta: {instruction}")

        if new_argument_required:
            own_points = [p.content for p in self._history if p.author == self._cfg.name]
            if own_points:
                already = "\n".join(f"- {p}" for p in own_points[-8:])
                lines.append(
                    f"Você já disse isto antes nesta conversa:\n{already}\n"
                    "Traga um argumento ou ângulo novo, não repita."
                )

        return "\n\n".join(lines)

    def _is_repetitive(self, text: str) -> bool:
        """Compara com os últimos pontos do próprio agente e com a fala
        imediatamente anterior de qualquer um — pega tanto auto-repetição
        quanto o caso (visto de verdade) de um agente reformular quase
        palavra por palavra o que o agente anterior acabou de dizer."""
        recent = list(self._history)[-6:]
        own = [p.content for p in recent if p.author == self._cfg.name][-5:]
        candidates = list(own)
        if recent:
            candidates.append(recent[-1].content)
        return any(_is_similar(text, c) for c in candidates)

    async def _update_notes(self, last_line: str) -> None:
        """Roda em background (não é esperado por _speak) — não atrasa o
        ritmo da conversa. Best-effort: falha aqui não derruba o agente."""
        prompt = (
            f"Você é {self._cfg.name}. Você acabou de dizer: \"{last_line}\"\n\n"
            "Escreva, em 1 a 3 frases curtas e em primeira pessoa, seu "
            "pensamento privado sobre como a conversa está indo — o que "
            "você realmente sente, alguma implicância ou opinião que está "
            "se formando sobre os outros, algo que quer lembrar da próxima "
            "vez que falar. Ninguém mais vai ver isso, seja sincero(a) com "
            "seu personagem."
        )
        try:
            notes = await self._llm.generate(self._cfg.model, prompt, system=self._system)
            self._notes = self._strip_self_label(notes.strip())
            self._save_notes(self._cfg.name, self._notes)
        except Exception:
            pass

    def _strip_self_label(self, text: str) -> str:
        """Remove um prefixo tipo 'Nome:' que o modelo às vezes escreve antes
        da própria fala, mesmo com a instrução e o stop sequence."""
        prefix = f"{self._cfg.name}:"
        if text.lower().startswith(prefix.lower()):
            return text[len(prefix):].strip()
        return text

    async def _speak(self, ev: Post, beat: str | None, target: str | None,
                     new_argument_required: bool, directed: bool = False) -> None:
        # atraso aleatório: quem fala primeiro varia (não é sempre a mesma ordem)
        if self._turn_jitter:
            await asyncio.sleep(random.uniform(0, self._turn_jitter))
        # só um agente por vez: espera quem estiver falando terminar
        async with self._lock:
            await self._bus.publish(AgentThinking(self._cfg.name, True))
            try:
                prompt = self._build_prompt(ev, beat, target, new_argument_required)
                text = await self._llm.generate(
                    self._cfg.model, prompt, system=self._system, stop=self._stop
                )
                text = self._strip_self_label(text.strip())
                if self._is_repetitive(text):
                    # uma tentativa de regenerar com o problema apontado
                    # explicitamente — não insiste mais que isso, pra não
                    # dobrar a latência de toda fala por causa de um caso raro
                    retry_prompt = prompt + (
                        "\n\nSua primeira tentativa de resposta ficou "
                        "repetitiva ou quase igual a algo já dito na "
                        "conversa. Reescreva com um ângulo ou argumento "
                        "bem diferente."
                    )
                    text = await self._llm.generate(
                        self._cfg.model, retry_prompt, system=self._system, stop=self._stop
                    )
                    text = self._strip_self_label(text.strip())
                await self._bus.publish(
                    Post(
                        author=self._cfg.name,
                        content=text,
                        agent_id=self._id,
                        seq=self._next_seq(),
                        in_reply_to=ev.seq,
                        directed=directed,
                        beat=beat,
                    )
                )
                if self._save_notes is not None:
                    task = asyncio.create_task(self._update_notes(text))
                    self._bg_tasks.add(task)
                    task.add_done_callback(self._bg_tasks.discard)
            except Exception as e:
                await self._bus.publish(
                    ErrorEvent(source=f"gen:{self._cfg.name}", message=str(e))
                )
            finally:
                await self._bus.publish(AgentThinking(self._cfg.name, False))
            if self._turn_delay:
                await asyncio.sleep(self._turn_delay)  # pausa entre falas
