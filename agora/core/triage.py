import re
from agora.config import TriageConfig
from agora.core.events import Post


def is_mentioned(agent_name: str, text: str) -> bool:
    pattern = rf"(?<!\w)@?{re.escape(agent_name)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def should_react(agent_name: str, triage: TriageConfig, post: Post,
                 agent_streak: int, max_agent_streak: int,
                 all_agent_names=()) -> bool:
    """Decide se o agente responde a `post`.

    - Mensagem do humano DIRIGIDA (menciona um ou mais agentes): só os
      mencionados respondem; os demais ficam de fora.
    - Menção do humano ao próprio agente: responde sempre.
    - Mensagem do humano sem menção a ninguém: todos os agentes reativos
      respondem (`triage.llm_relevance`).
    - Mensagem de outro agente: só em modo reativo e enquanto a rajada de
      posts de agentes desde a última fala humana estiver abaixo do limite.
      Menção entre agentes NÃO fura esse teto (senão entram em loop citando
      os nomes uns dos outros).
    """
    human_msg = post.agent_id is None

    if triage.mentions and human_msg and is_mentioned(agent_name, post.content):
        return True

    # mensagem do humano dirigida a outro(s): não me meto
    if human_msg and any(is_mentioned(n, post.content) for n in all_agent_names):
        return False

    if not triage.llm_relevance:
        return False
    if human_msg:
        return True
    return agent_streak < max_agent_streak
