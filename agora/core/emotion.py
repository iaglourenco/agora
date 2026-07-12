from dataclasses import dataclass

BASELINE = {"patience": 70.0, "confidence": 70.0, "annoyance": 10.0, "interest": 60.0}
DECAY_RATE = 0.1  # fração de aproximação ao baseline por ciclo do Diretor


@dataclass
class EmotionalState:
    patience: float = BASELINE["patience"]
    confidence: float = BASELINE["confidence"]
    annoyance: float = BASELINE["annoyance"]
    interest: float = BASELINE["interest"]

    def clamped(self) -> "EmotionalState":
        return EmotionalState(**{
            k: max(0.0, min(100.0, getattr(self, k))) for k in BASELINE
        })


def _label(value: float, low: str, mid: str, high: str) -> str:
    if value < 34:
        return low
    if value < 67:
        return mid
    return high


def describe(state: EmotionalState) -> str:
    parts = [
        _label(state.patience, "pouca paciência", "paciência normal", "muita paciência"),
        _label(state.confidence, "pouco confiante", "confiança normal", "muito confiante"),
        _label(state.annoyance, "tranquilo(a)", "meio incomodado(a)", "bastante irritado(a)"),
        _label(state.interest, "pouco interessado(a) no assunto",
              "interesse normal no assunto", "muito interessado(a) no assunto"),
    ]
    return "Seu humor agora: você está " + ", ".join(parts) + "."


class EmotionStore:
    """Estado emocional por agente. Central (não por Agent) porque o Diretor
    pode mudar o humor de alguém que não é quem está falando neste turno."""

    def __init__(self) -> None:
        self._states: dict[str, EmotionalState] = {}

    def get(self, name: str) -> EmotionalState:
        return self._states.setdefault(name, EmotionalState())

    def describe(self, name: str) -> str:
        return describe(self.get(name))

    def decay_all(self, rate: float = DECAY_RATE) -> None:
        for name, state in list(self._states.items()):
            self._states[name] = EmotionalState(**{
                k: getattr(state, k) + (BASELINE[k] - getattr(state, k)) * rate
                for k in BASELINE
            })

    def apply_deltas(self, deltas: dict[str, dict[str, float]]) -> None:
        for name, dims in deltas.items():
            state = self.get(name)
            updated = EmotionalState(**{
                k: getattr(state, k) + float(dims.get(k, 0.0)) for k in BASELINE
            })
            self._states[name] = updated.clamped()
