from dataclasses import dataclass


@dataclass(frozen=True)
class Post:
    author: str
    content: str
    agent_id: int | None   # None => post do humano
    seq: int
    in_reply_to: int | None = None
    directed: bool = False  # resposta direta a menção (não deve virar cascata)
    beat: str | None = None  # challenge|concede|ask_question|joke|tell_story|change_subject|support|None


@dataclass(frozen=True)
class DiscussionEnded:
    reason: str            # "manual" | "quiescence" | "max_posts"


@dataclass(frozen=True)
class ErrorEvent:
    source: str
    message: str


@dataclass(frozen=True)
class AgentThinking:
    author: str
    active: bool           # True = começou a gerar; False = terminou


@dataclass(frozen=True)
class SpeakerChosen:
    """Publicado pelo Director: só o agente nomeado deve responder."""
    agent_name: str
    beat: str | None = None         # challenge|concede|ask_question|joke|tell_story|change_subject|support|None
    target: str | None = None       # a quem o beat se dirige, se houver
    new_argument_required: bool = False
    in_reply_to: int | None = None  # seq do Post que motivou a decisão
    directed: bool = False          # resposta focada (não deve virar cascata)


@dataclass(frozen=True)
class EmotionChanged:
    """Snapshot do humor de todos os agentes, publicado pelo Director sempre
    que aplica deltas."""
    states: dict[str, dict[str, float]]  # nome -> {patience, confidence, annoyance, interest}
    total_delta: float = 0.0             # soma de abs(delta) aplicada neste ciclo (0 = sem mudança real)


Event = Post | DiscussionEnded | ErrorEvent | AgentThinking | SpeakerChosen | EmotionChanged
