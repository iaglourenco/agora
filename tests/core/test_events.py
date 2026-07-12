from agora.core.events import Post, DiscussionEnded, ErrorEvent


def test_post_fields():
    p = Post(author="Sofia", content="olá", agent_id=1, seq=3)
    assert p.author == "Sofia"
    assert p.content == "olá"
    assert p.agent_id == 1
    assert p.seq == 3
    assert p.in_reply_to is None


def test_human_post_has_no_agent_id():
    p = Post(author="Iago", content="oi", agent_id=None, seq=0)
    assert p.agent_id is None


def test_post_is_frozen():
    import dataclasses
    p = Post(author="X", content="y", agent_id=None, seq=0)
    try:
        p.content = "z"
        assert False, "deveria ser imutável"
    except dataclasses.FrozenInstanceError:
        pass


def test_discussion_ended_reason():
    e = DiscussionEnded(reason="quiescence")
    assert e.reason == "quiescence"


def test_error_event():
    e = ErrorEvent(source="ollama", message="timeout")
    assert e.source == "ollama"
    assert e.message == "timeout"
