import re


def _matches(needle: str, text: str) -> bool:
    pattern = rf"(?<!\w)@?{re.escape(needle)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def is_mentioned(agent_name: str, text: str) -> bool:
    if _matches(agent_name, text):
        return True
    # nomes com mais de uma palavra (ex.: "Seu Osvaldo"): também casa pelo
    # último token, já que as pessoas costumam chamar sem título/prefixo
    last = agent_name.split()[-1]
    return last != agent_name and _matches(last, text)
