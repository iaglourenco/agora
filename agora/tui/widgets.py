from agora.core.events import Post


def format_post(post: Post) -> str:
    return f"{post.author}: {post.content}"
