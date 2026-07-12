import re


def is_mentioned(agent_name: str, text: str) -> bool:
    pattern = rf"(?<!\w)@?{re.escape(agent_name)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def any_agent_mentioned(agent_names, text: str) -> bool:
    return any(is_mentioned(name, text) for name in agent_names)
