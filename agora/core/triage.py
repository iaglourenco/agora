import re


def is_mentioned(agent_name: str, text: str) -> bool:
    pattern = rf"(?<!\w)@?{re.escape(agent_name)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None
