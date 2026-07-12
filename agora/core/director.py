import random
from agora.core.bus import EventBus
from agora.core.events import Post, DiscussionEnded, ErrorEvent, SpeakerChosen
from agora.core.triage import is_mentioned
from agora.core.emotion import EmotionStore

BEATS = (
    "challenge", "concede", "ask_question", "joke",
    "tell_story", "change_subject", "support",
)

# frases curtas que pausam o Diretor de verdade (sem depender do LLM
# interpretar corretamente um pedido de silêncio, o que se mostrou pouco
# confiável na prática)
_STOP_STEMS = (
    "parem", "pare", "para", "chega", "silêncio", "silencio", "calma",
    "quieto", "quietos", "cala a boca", "ninguém fala", "ninguem fala",
    "vocês não estão me escutando", "voces nao estao me escutando",
    "eu quero falar", "deixa eu falar",
)


def _is_stop_command(text: str) -> bool:
    normalized = text.strip().lower().rstrip("!.?,;: ")
    if not normalized or len(normalized.split()) > 6:
        return False  # frase longa: não trata como comando de silêncio
    return any(normalized == stem or normalized.startswith(stem + " ")
              for stem in _STOP_STEMS)


def build_planner_prompt(history, agents_info) -> str:
    transcript = ("\n".join(f"{p.author}: {p.content}" for p in history)
                 or "(sem histórico ainda)")
    roster = "\n".join(
        f"- {a['name']}: {a['persona_short']} (humor: {a['mood']})"
        for a in agents_info
    )
    return (
        "Você é o diretor de uma conversa em grupo. Escolha quem fala a seguir.\n\n"
        f"Participantes disponíveis:\n{roster}\n\n"
        f"Histórico recente:\n{transcript}\n\n"
        f"Beats possíveis: {', '.join(BEATS)}.\n\n"
        "Responda em JSON com exatamente estes campos:\n"
        '{"next_speaker": "<nome exato de um participante>", '
        '"beat": "<um dos beats>", '
        '"target": "<nome ou null>", '
        '"emotion_deltas": {"<nome>": {"confidence": <numero>, '
        '"annoyance": <numero>, "patience": <numero>, "interest": <numero>}}}\n\n'
        "Os números de emotion_deltas são inteiros de -20 a 20 (0 = sem mudança; "
        "só inclua ali quem realmente teve o humor afetado por esta rodada, não "
        "precisa incluir todo mundo).\n"
        "Prefira variar quem fala (não escolha sempre o mesmo) e prefira beats "
        "que criem tensão real (challenge, ask_question) em vez de só concordar."
    )


class Director:
    """Decide quem fala a seguir e o beat da fala.

    Casos especiais que NÃO passam pelo planejador (mais rápidos e
    determinísticos):
    - o humano menciona um agente diretamente -> o próprio agente responde;
    - a conversa está "focada" num agente (mencionado antes, sem trocar de
      alvo) -> mensagens seguintes sem menção continuam indo só pra ele;
    - o humano manda uma frase de parar (ex.: "parem") -> ninguém é
      despachado nesta rodada.
    """

    def __init__(self, bus: EventBus, llm, model: str, agent_configs,
                 emotion_store: EmotionStore, max_agent_streak: int = 6,
                 remember_last: int = 20) -> None:
        self._bus = bus
        self._llm = llm
        self._model = model
        self._agents = list(agent_configs)
        self._names = [a.name for a in self._agents]
        self._eligible = [a.name for a in self._agents if a.triage.director_eligible]
        self._emotion = emotion_store
        self._max_streak = max_agent_streak
        self._history_len = remember_last
        self._last_speaker: str | None = None

    async def run(self) -> None:
        q = self._bus.subscribe()
        self._queue = q
        streak = 0
        history: list[Post] = []
        focus: str | None = None  # agente em conversa 1:1 com o humano, se houver
        try:
            while True:
                ev = await q.get()
                if isinstance(ev, DiscussionEnded):
                    break
                if not isinstance(ev, Post):
                    continue

                history.append(ev)
                if len(history) > self._history_len:
                    history = history[-self._history_len:]

                if ev.agent_id is None:
                    streak = 0

                    if _is_stop_command(ev.content):
                        continue  # pedido de silêncio: não despacha ninguém

                    mentioned = [n for n in self._eligible if is_mentioned(n, ev.content)]
                    if len(mentioned) == 1:
                        focus = mentioned[0]
                        continue  # o próprio agente responde (fast-path)
                    if len(mentioned) > 1:
                        focus = None  # mencionou vários: abre pro grupo de novo
                        continue  # cada mencionado responde (fast-path)

                    if focus is not None:
                        # sem menção, mas ainda em papo focado: só quem está
                        # em foco responde, sem gastar o planejador.
                        # new_argument_required=True evita repetir a mesma
                        # frase várias vezes numa conversa 1:1 longa.
                        await self._bus.publish(SpeakerChosen(
                            agent_name=focus, directed=True,
                            new_argument_required=True, in_reply_to=ev.seq))
                        continue
                else:
                    streak += 1
                    if ev.directed:
                        continue  # foi resposta focada/direta: não vira cascata

                if not self._eligible or streak >= self._max_streak:
                    continue  # ninguém elegível ou rajada esgotada: espera o humano

                await self._plan_and_dispatch(ev, history)
        finally:
            self._bus.unsubscribe(q)

    async def _plan_and_dispatch(self, ev: Post, history: list[Post]) -> None:
        agents_info = [
            {"name": a.name, "persona_short": a.persona[:80],
             "mood": self._emotion.describe(a.name)}
            for a in self._agents if a.name in self._eligible
        ]
        prompt = build_planner_prompt(history, agents_info)

        try:
            plan = await self._llm.generate_json(self._model, prompt)
            next_speaker = plan["next_speaker"]
            if next_speaker not in self._eligible:
                raise ValueError(f"next_speaker inválido: {next_speaker!r}")
            beat = plan.get("beat") if plan.get("beat") in BEATS else "support"
            target = plan.get("target")
            if target in (None, "null", "none", "None", ""):
                target = None
            if target == next_speaker:
                target = None  # nunca instrua alguém a se dirigir a si mesmo
            deltas = plan.get("emotion_deltas") or {}
        except Exception as e:
            await self._bus.publish(ErrorEvent(source="director", message=str(e)))
            next_speaker = random.choice(self._eligible)
            beat, target, deltas = "support", None, {}

        # sempre True: o lembrete "você já disse X" é barato (não faz nada
        # se o agente ainda não falou) e evitar repetição é quase sempre
        # bom, então não depende do planejador (modelo pequeno) julgar
        # certo se a repetição é ou não um risco desta vez
        new_arg = True

        # a chamada acima leva ~1s; se chegou evento novo enquanto isso (ex.:
        # o humano mudou de assunto ou mencionou alguém), essa decisão já
        # nasceu obsoleta — descarta e deixa o evento novo ser processado
        if not self._queue.empty():
            return

        # nunca deixa o mesmo falar duas vezes seguidas se houver outra opção:
        # turnos consecutivos do mesmo agente pioram a confusão de identidade
        # do modelo (ele passa a se referir a si mesmo na terceira pessoa)
        others = [n for n in self._eligible if n != self._last_speaker]
        if next_speaker == self._last_speaker and others:
            next_speaker = random.choice(others)
            target = None

        self._last_speaker = next_speaker

        self._emotion.decay_all()
        if deltas:
            self._emotion.apply_deltas(deltas)

        await self._bus.publish(SpeakerChosen(
            agent_name=next_speaker, beat=beat, target=target,
            new_argument_required=new_arg, in_reply_to=ev.seq,
        ))
