import json
import sqlite3
from agora.core.events import Post, DiscussionEnded, ErrorEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    config_path TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    ended_at TEXT,
    status TEXT DEFAULT 'running'
);
CREATE TABLE IF NOT EXISTS agents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    name TEXT NOT NULL,
    persona TEXT,
    model TEXT
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    agent_id INTEGER,
    author_name TEXT NOT NULL,
    content TEXT NOT NULL,
    seq INTEGER NOT NULL,
    in_reply_to INTEGER,
    beat TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS persona_memory (
    name TEXT PRIMARY KEY,
    notes TEXT,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class SqliteStore:
    def __init__(self, path: str) -> None:
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._agent_ids: dict[str, int] = {}

    def init_schema(self) -> None:
        self._conn.executescript(SCHEMA)
        for stmt in (
            "ALTER TABLE sessions ADD COLUMN config_path TEXT",
            "ALTER TABLE posts ADD COLUMN beat TEXT",
        ):
            try:
                # bancos criados antes destas colunas existirem
                self._conn.execute(stmt)
            except sqlite3.OperationalError:
                pass  # coluna já existe
        self._conn.commit()

    def create_session(self, cfg, config_path: str | None = None) -> int:
        cur = self._conn.execute(
            "INSERT INTO sessions (topic, config_path) VALUES (?,?)",
            ("", config_path),
        )
        sid = cur.lastrowid
        self._agent_ids = {}
        for a in cfg.agents:
            c = self._conn.execute(
                "INSERT INTO agents (session_id, name, persona, model) "
                "VALUES (?,?,?,?)",
                (sid, a.name, a.persona, a.model),
            )
            self._agent_ids[a.name] = c.lastrowid
        self._conn.commit()
        return sid

    def agent_id_for(self, name: str) -> int | None:
        return self._agent_ids.get(name)

    def latest_session_id(self) -> int | None:
        row = self._conn.execute(
            "SELECT id FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
        return row["id"] if row else None

    def session_exists(self, session_id: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM sessions WHERE id=?", (session_id,)).fetchone()
        return row is not None

    def config_path_for(self, session_id: int) -> str | None:
        row = self._conn.execute(
            "SELECT config_path FROM sessions WHERE id=?", (session_id,)).fetchone()
        return row["config_path"] if row else None

    def list_sessions(self, limit: int = 10) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT s.id, s.status, s.created_at, "
            "(SELECT content FROM posts WHERE session_id=s.id "
            " ORDER BY seq LIMIT 1) AS preview "
            "FROM sessions s ORDER BY s.id DESC LIMIT ?", (limit,),
        ).fetchall()

    def resume_session(self, session_id: int) -> bool:
        """Recarrega os agent_id da sessão existente e reabre pra novos posts.
        Retorna False se a sessão não existir."""
        rows = self._conn.execute(
            "SELECT id, name FROM agents WHERE session_id=?", (session_id,),
        ).fetchall()
        if not rows:
            return False
        self._agent_ids = {r["name"]: r["id"] for r in rows}
        self._conn.execute(
            "UPDATE sessions SET status='running', ended_at=NULL WHERE id=?",
            (session_id,),
        )
        self._conn.commit()
        return True

    def record(self, session_id: int, event) -> None:
        type_name = type(event).__name__
        self._conn.execute(
            "INSERT INTO events (session_id, type, payload_json) VALUES (?,?,?)",
            (session_id, type_name, json.dumps(event.__dict__, ensure_ascii=False)),
        )
        if isinstance(event, Post):
            self._conn.execute(
                "INSERT INTO posts (session_id, agent_id, author_name, content, "
                "seq, in_reply_to, beat) VALUES (?,?,?,?,?,?,?)",
                (session_id, event.agent_id, event.author, event.content,
                 event.seq, event.in_reply_to, event.beat),
            )
        self._conn.commit()

    def load_posts(self, session_id: int) -> list[Post]:
        rows = self._conn.execute(
            "SELECT agent_id, author_name, content, seq, in_reply_to, beat "
            "FROM posts WHERE session_id=? ORDER BY seq", (session_id,),
        ).fetchall()
        return [
            Post(author=r["author_name"], content=r["content"],
                 agent_id=r["agent_id"], seq=r["seq"], in_reply_to=r["in_reply_to"],
                 beat=r["beat"])
            for r in rows
        ]

    def load_persona_notes(self, name: str) -> str | None:
        """Pensamento privado que o próprio agente escreveu sobre si mesmo —
        persiste entre sessões diferentes (mesmo trocando de YAML/assunto),
        chaveado só pelo nome."""
        row = self._conn.execute(
            "SELECT notes FROM persona_memory WHERE name=?", (name,)).fetchone()
        return row["notes"] if row else None

    def save_persona_notes(self, name: str, notes: str) -> None:
        self._conn.execute(
            "INSERT INTO persona_memory (name, notes, updated_at) "
            "VALUES (?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(name) DO UPDATE SET notes=excluded.notes, "
            "updated_at=excluded.updated_at",
            (name, notes),
        )
        self._conn.commit()

    def end_session(self, session_id: int, reason: str) -> None:
        self._conn.execute(
            "UPDATE sessions SET status=?, ended_at=CURRENT_TIMESTAMP WHERE id=?",
            (reason, session_id),
        )
        self._conn.commit()
