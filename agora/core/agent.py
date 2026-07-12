import asyncio
import random
from collections import deque
from agora.config import SocialConfig
from agora.core.bus import EventBus
from agora.core.events import Post, DiscussionEnded, ErrorEvent, AgentThinking
from agora.core.triage import should_react


def build_system_prompt(cfg, rules=(), social=None) -> str:
    """Combina persona + debate_style (do AgentConfig) + regras globais do
    debate + comportamento social num único system prompt."""
    parts = [cfg.persona]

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
        max_agent_streak: int = 6,
        speaking_lock=None,
        turn_delay: float = 0.0,
        turn_jitter: float = 0.0,
        all_agent_names=(),
        rules=(),
        social=None,
    ) -> None:
        self._cfg = cfg
        self._id = agent_id
        self._bus = bus
        self._llm = llm
        self._next_seq = seq_counter
        self._max_streak = max_agent_streak
        # trava compartilhada: só um agente fala por vez (sensação de conversa)
        self._lock = speaking_lock or asyncio.Lock()
        self._turn_delay = turn_delay
        self._turn_jitter = turn_jitter
        self._all_names = tuple(all_agent_names)
        self._social = social or SocialConfig()
        self._system = build_system_prompt(cfg, rules, self._social)
        # memória: últimos N posts da conversa (inclui os do próprio agente)
        self._history: deque[Post] = deque(maxlen=self._social.remember_last)

    async def run(self) -> None:
        q = self._bus.subscribe()
        # posts seguidos de agentes desde a última fala do humano
        streak = 0
        try:
            while True:
                ev = await q.get()
                if isinstance(ev, DiscussionEnded):
                    break
                if not isinstance(ev, Post):
                    continue
                self._history.append(ev)
                # atualiza a rajada com base na autoria deste post
                if ev.agent_id is None:
                    streak = 0  # humano falou: zera
                else:
                    streak += 1  # mais um post de agente (inclui o próprio)
                if ev.author == self._cfg.name:
                    continue  # não reage ao próprio post
                if not should_react(
                    self._cfg.name,
                    self._cfg.triage,
                    ev,
                    streak,
                    self._max_streak,
                    self._all_names,
                ):
                    continue
                await self._speak(ev)
        finally:
            self._bus.unsubscribe(q)

    def _build_prompt(self, ev: Post) -> str:
        if self._history:
            transcript = "\n".join(f"{p.author}: {p.content}" for p in self._history)
        else:
            transcript = f'{ev.author}: "{ev.content}"'
        lines = [
            "Você está num grupo de conversa com outros agentes e um humano.",
            f"Histórico recente da conversa:\n{transcript}",
            f"Responda à mensagem mais recente, de {ev.author}, de forma "
            f"breve e em primeira pessoa.",
        ]
        if random.random() < self._social.ask_questions_probability:
            lines.append("Nesta resposta, faça uma pergunta a alguém do grupo.")
        if random.random() < self._social.change_opinion_probability:
            lines.append(
                "Nesta resposta, considere mudar de opinião ou concordar com "
                "um ponto do lado oposto."
            )
        return "\n\n".join(lines)

    async def _speak(self, ev: Post) -> None:
        # atraso aleatório: quem fala primeiro varia (não é sempre a mesma ordem)
        if self._turn_jitter:
            await asyncio.sleep(random.uniform(0, self._turn_jitter))
        # só um agente por vez: espera quem estiver falando terminar
        async with self._lock:
            await self._bus.publish(AgentThinking(self._cfg.name, True))
            try:
                prompt = self._build_prompt(ev)
                text = await self._llm.generate(
                    self._cfg.model, prompt, system=self._system
                )
                await self._bus.publish(
                    Post(
                        author=self._cfg.name,
                        content=text.strip(),
                        agent_id=self._id,
                        seq=self._next_seq(),
                        in_reply_to=ev.seq,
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
