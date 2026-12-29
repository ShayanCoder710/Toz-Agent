from pathlib import Path

import config

MEMORY_FILES = {
    "memory": ("MEMORY.md", config.MEMORY_MAX_CHARS, "agent notes: environment, conventions, things learned"),
    "user": ("USER.md", config.USER_MAX_CHARS, "user profile: preferences, language, style, expectations"),
}


def memory_dir():
    path = Path(config.MEMORY_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def entry(target):
    key = str(target or "memory").strip().lower()
    if key in ("agent", "notes", "self"):
        key = "memory"
    if key not in MEMORY_FILES:
        raise ValueError("target must be memory or user")
    return key, MEMORY_FILES[key]


def file_path(target):
    key, (name, _, _) = entry(target)
    return memory_dir() / name


def read_memory(target):
    path = file_path(target)
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def snapshot():
    parts = []
    for target in ("memory", "user"):
        text = read_memory(target).strip()
        _, (name, limit, _) = entry(target)
        if len(text) > limit:
            text = text[:limit].rstrip()
        if text:
            parts.append(f"{name}:\n{text}")
    return "\n\n".join(parts)


def manage_memory(target, action, content="", old_text=""):
    key, (name, limit, purpose) = entry(target)
    action = str(action or "").strip().lower()
    content = str(content or "").strip()
    old_text = str(old_text or "")
    current = read_memory(target)
    if action == "add":
        if not content:
            raise ValueError("content is required for add")
        if content in current:
            return f"{name} already has this note"
        updated = (current.rstrip() + "\n" + content + "\n").lstrip("\n") if current.strip() else content + "\n"
    elif action == "patch":
        if not old_text or old_text not in current:
            raise ValueError("old_text was not found in " + name)
        if not content:
            raise ValueError("content is required for patch")
        updated = current.replace(old_text, content, 1)
    elif action == "remove":
        needle = old_text or content
        if not needle:
            raise ValueError("old_text or content is required for remove")
        if needle not in current:
            raise ValueError("text was not found in " + name)
        lines = [line for line in current.splitlines() if needle not in line]
        updated = "\n".join(lines).strip()
        updated = updated + "\n" if updated else ""
    else:
        raise ValueError("action must be add, patch or remove")
    if len(updated.strip()) > limit:
        raise ValueError(
            f"{name} is full ({len(updated.strip())}/{limit} characters). "
            "Remove or shorten old entries first."
        )
    file_path(target).write_text(updated, encoding="utf-8")
    return f"{name} ({purpose}) updated: {len(updated.strip())}/{limit} characters"


def clear_memory(target):
    key = str(target or "all").strip().lower()
    if key == "all":
        for name in ("memory", "user"):
            file_path(name).write_text("", encoding="utf-8")
        from . import experience

        experience.lesson_path().write_text("", encoding="utf-8")
        return "all memory cleared"
    if key == "lessons":
        from . import experience

        experience.lesson_path().write_text("", encoding="utf-8")
        return "lessons cleared"
    entry(key)
    file_path(key).write_text("", encoding="utf-8")
    return f"{key} memory cleared"


def recall_conversations(query, limit=None):
    import re

    from extensions import db
    from models import Conversation, Message
    from services.commands import parse_command

    limit = limit or config.RECALL_LIMIT
    terms = [
        term
        for term in re.findall(r"[\w\u0600-\u06FF]+", str(query or "").lower())
        if len(term) >= 2
    ][:5]
    if not terms:
        raise ValueError("query is required")
    rows = (
        db.session.query(
            Message.id,
            Message.role,
            Message.content,
            Message.created_at,
            Conversation.title,
        )
        .join(Conversation)
        .filter(Message.role.in_(("user", "assistant")))
        .order_by(Message.id.desc())
        .limit(3000)
        .all()
    )
    scored = []
    for row in rows:
        content = row.content or ""
        if not content.strip():
            continue
        if row.role == "user" and parse_command(content) is not None:
            continue
        haystack = content.lower()
        score = sum(1 for term in terms if term in haystack)
        if score:
            scored.append((score, row.id, row.title, row.role, row.created_at, content))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    picked = []
    seen = set()
    for score, msg_id, title, role, created, content in scored:
        key = (title, content[:120])
        if key in seen:
            continue
        seen.add(key)
        snippet = " ".join(content.split())
        if len(snippet) > 360:
            snippet = snippet[:360] + " ..."
        date = created.date().isoformat() if created else ""
        who = "User" if role == "user" else "Assistant"
        picked.append(f"[{date}] {title} - {who}: {snippet}")
        if len(picked) >= limit:
            break
    if not picked:
        return "no matching past conversations"
    return "\n".join(picked)
