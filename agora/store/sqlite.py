import json
import sqlite3
from agora.core.events import Post, DiscussionEnded, ErrorEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    ended_at TEXT,
    status TEXT DEFAULT 'running'
);
CREATE TABLE IF NOT EXISTS agents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    name TEXT NOT NULL,
    persona TEXT,
    model TEXT,
    voice_engine TEXT,
    voice_model TEXT
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    agent_id INTEGER,
    author_name TEXT NOT NULL,
    content TEXT NOT NULL,
    seq INTEGER NOT NULL,
    in_reply_to INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class SqliteStore:
    def __init__(self, path: str) -> None:
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._agent_ids: dict[str, int] = {}

    def init_schema(self) -> None:
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def create_session(self, cfg) -> int:
        cur = self._conn.execute(
            "INSERT INTO sessions (topic) VALUES (?)", (cfg.topic,)
        )
        sid = cur.lastrowid
        self._agent_ids = {}
        for a in cfg.agents:
            c = self._conn.execute(
                "INSERT INTO agents (session_id, name, persona, model, "
                "voice_engine, voice_model) VALUES (?,?,?,?,?,?)",
                (sid, a.name, a.persona, a.model, a.voice.engine, a.voice.model),
            )
            self._agent_ids[a.name] = c.lastrowid
        self._conn.commit()
        return sid

    def agent_id_for(self, name: str) -> int | None:
        return self._agent_ids.get(name)

    def record(self, session_id: int, event) -> None:
        type_name = type(event).__name__
        self._conn.execute(
            "INSERT INTO events (session_id, type, payload_json) VALUES (?,?,?)",
            (session_id, type_name, json.dumps(event.__dict__, ensure_ascii=False)),
        )
        if isinstance(event, Post):
            self._conn.execute(
                "INSERT INTO posts (session_id, agent_id, author_name, content, "
                "seq, in_reply_to) VALUES (?,?,?,?,?,?)",
                (session_id, event.agent_id, event.author, event.content,
                 event.seq, event.in_reply_to),
            )
        self._conn.commit()

    def load_posts(self, session_id: int) -> list[Post]:
        rows = self._conn.execute(
            "SELECT agent_id, author_name, content, seq, in_reply_to "
            "FROM posts WHERE session_id=? ORDER BY seq", (session_id,),
        ).fetchall()
        return [
            Post(author=r["author_name"], content=r["content"],
                 agent_id=r["agent_id"], seq=r["seq"], in_reply_to=r["in_reply_to"])
            for r in rows
        ]

    def end_session(self, session_id: int, reason: str) -> None:
        self._conn.execute(
            "UPDATE sessions SET status=?, ended_at=CURRENT_TIMESTAMP WHERE id=?",
            (reason, session_id),
        )
        self._conn.commit()
