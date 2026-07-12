from agora.store.sqlite import SqliteStore
from agora.core.events import Post, ErrorEvent
from agora.config import (
    DiscussionConfig, HumanConfig, Limits, AgentConfig, VoiceConfig, TriageConfig,
)


def make_cfg():
    return DiscussionConfig(
        topic="T",
        human=HumanConfig(name="Iago", persona=None),
        limits=Limits(max_posts=10, quiescence_cycles=2, max_concurrent_gen=2),
        agents=[
            AgentConfig("Sofia", "llama3.1", "cética",
                        VoiceConfig("piper", "pt_BR-faber-medium"),
                        TriageConfig(True, True)),
        ],
    )


def fresh_store():
    s = SqliteStore(":memory:")
    s.init_schema()
    return s


def test_create_session_and_agents():
    s = fresh_store()
    sid = s.create_session(make_cfg())
    assert isinstance(sid, int)
    assert s.agent_id_for("Sofia") is not None
    assert s.agent_id_for("Fantasma") is None


def test_record_and_load_posts_in_order():
    s = fresh_store()
    sid = s.create_session(make_cfg())
    aid = s.agent_id_for("Sofia")
    s.record(sid, Post(author="Iago", content="oi", agent_id=None, seq=0))
    s.record(sid, Post(author="Sofia", content="olá", agent_id=aid, seq=1))
    posts = s.load_posts(sid)
    assert [p.seq for p in posts] == [0, 1]
    assert posts[0].agent_id is None
    assert posts[1].author == "Sofia"


def test_error_event_recorded_without_post_row():
    s = fresh_store()
    sid = s.create_session(make_cfg())
    s.record(sid, ErrorEvent(source="ollama", message="timeout"))
    assert s.load_posts(sid) == []


def test_end_session_sets_reason():
    s = fresh_store()
    sid = s.create_session(make_cfg())
    s.end_session(sid, "manual")
    row = s._conn.execute(
        "SELECT status FROM sessions WHERE id=?", (sid,)
    ).fetchone()
    assert row[0] == "manual"
