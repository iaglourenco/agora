import re
from agora.config import TriageConfig
from agora.core.events import Post


def is_mentioned(agent_name: str, text: str) -> bool:
    pattern = rf"(?<!\w)@?{re.escape(agent_name)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


async def should_react(agent_name: str, model: str, triage: TriageConfig,
                       post: Post, llm) -> bool:
    if triage.mentions and is_mentioned(agent_name, post.content):
        return True
    if triage.llm_relevance:
        question = (
            f"Discussão em andamento. Última mensagem de {post.author}: "
            f'"{post.content}"'
        )
        return await llm.is_relevant(model, question)
    return False
