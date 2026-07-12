import asyncio
import random
from collections import deque
from agora.config import SocialConfig
from agora.core.bus import EventBus
from agora.core.events import Post, DiscussionEnded, ErrorEvent, AgentThinking, SpeakerChosen
from agora.core.triage import is_mentioned

BEAT_INSTRUCTIONS = {
    "challenge": "Conteste o ponto anterior com um contra-argumento.",
    "concede": "Reconheça que o outro lado tem razão nesse ponto.",
    "ask_question": "Faça uma pergunta direta a alguém do grupo.",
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
        # memória: últimos N posts da conversa (inclui os do próprio agente)
        self._history: deque[Post] = deque(maxlen=self._social.remember_last)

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
            "Histórico recente da conversa em grupo (é só contexto — sua "
            f"resposta deve ser somente a SUA fala, não continue esse formato):"
            f"\n{transcript}",
        ]

        if self._emotion is not None:
            lines.append(self._emotion.describe(self._cfg.name))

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
                already = "\n".join(f"- {p}" for p in own_points[-5:])
                lines.append(
                    f"Você já disse isto antes nesta conversa:\n{already}\n"
                    "Traga um argumento ou ângulo novo, não repita."
                )

        return "\n\n".join(lines)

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
                await self._bus.publish(
                    Post(
                        author=self._cfg.name,
                        content=text,
                        agent_id=self._id,
                        seq=self._next_seq(),
                        in_reply_to=ev.seq,
                        directed=directed,
                    )
                )
            except Exception as e:
                await self._bus.publish(
                    ErrorEvent(source=f"gen:{self._cfg.name}", message=str(e))
                )
            finally:
                await self._bus.publish(AgentThinking(self._cfg.name, False))
            if self._turn_delay:
                await asyncio.sleep(self._turn_delay)  # pausa entre falas
