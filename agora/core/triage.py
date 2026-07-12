import re
from agora.config import TriageConfig
from agora.core.events import Post


def is_mentioned(agent_name: str, text: str) -> bool:
    pattern = rf"(?<!\w)@?{re.escape(agent_name)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def should_react(agent_name: str, triage: TriageConfig, post: Post,
                 agent_streak: int, max_agent_streak: int) -> bool:
    """Decide se o agente responde a `post`.

    - Menção do HUMANO (@nome): responde sempre (o humano pode convocar
      qualquer agente a qualquer momento).
    - Mensagem do humano sem menção: responde se estiver em modo reativo
      (`triage.llm_relevance`).
    - Mensagem de outro agente: só em modo reativo e apenas enquanto a
      rajada de posts de agentes desde a última fala humana estiver abaixo
      do limite. A menção de um agente a outro NÃO fura esse teto — senão os
      agentes, citando os nomes uns dos outros, entram em loop infinito.
    """
    human_msg = post.agent_id is None

    if triage.mentions and human_msg and is_mentioned(agent_name, post.content):
        return True
    if not triage.llm_relevance:
        return False
    if human_msg:
        return True
    return agent_streak < max_agent_streak
