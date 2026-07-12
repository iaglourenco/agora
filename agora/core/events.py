from dataclasses import dataclass


@dataclass(frozen=True)
class Post:
    author: str
    content: str
    agent_id: int | None   # None => post do humano
    seq: int
    in_reply_to: int | None = None


@dataclass(frozen=True)
class DiscussionEnded:
    reason: str            # "manual" | "quiescence" | "max_posts"


@dataclass(frozen=True)
class ErrorEvent:
    source: str
    message: str


Event = Post | DiscussionEnded | ErrorEvent
