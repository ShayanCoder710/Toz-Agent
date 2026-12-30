from . import facts


def target_key(target):
    key = str(target or "memory").strip().lower()
    if key in ("agent", "notes", "self"):
        key = "memory"
    if key in ("profile", "preference", "preferences"):
        key = "user"
    if key not in ("memory", "user"):
        raise ValueError("target must be memory or user")
    return key


def label_for(kind):
    return "MEMORY.md" if kind == "memory" else "USER.md"


def read_memory(target):
    return facts.kind_text(target_key(target))


def snapshot():
    parts = []
    for target in ("memory", "user"):
        text = read_memory(target).strip()
        if target == "memory":
            limit = facts.LIMITS["memory"][0]
        else:
            limit = facts.LIMITS["user"][0]
        if len(text) > limit:
            text = text[:limit].rstrip()
        if text:
            parts.append(f"{label_for(target)}:\n{text}")
    return "\n\n".join(parts)


def manage_memory(target, action, content="", old_text=""):
    kind = target_key(target)
    label = label_for(kind)
    action = str(action or "").strip().lower()
    content = str(content or "").strip()
    old_text = str(old_text or "")
    rows = facts.list_facts(kind)
    if action == "add":
        if not content:
            raise ValueError("content is required for add")
        if kind == "user" and facts.looks_like_self_description(content):
            raise ValueError("content does not describe the user")
        if kind == "memory" and facts.looks_trivial_note(content):
            raise ValueError("content is too obvious to save")
        if any(content.lower() in str(row["content"]).lower() for row in rows):
            return f"{label} already has this note"
        facts.add_fact(kind, content)
    elif action == "patch":
        if not old_text:
            raise ValueError("old_text was not found in " + label)
        if not content:
            raise ValueError("content is required for patch")
        found = next((row for row in rows if old_text in str(row["content"])), None)
        if found is None:
            raise ValueError("old_text was not found in " + label)
        updated = str(found["content"]).replace(old_text, content, 1)
        if kind == "user" and facts.looks_like_self_description(updated):
            raise ValueError("content does not describe the user")
        if kind == "memory" and facts.looks_trivial_note(updated):
            raise ValueError("content is too obvious to save")
        facts.update_fact(found["id"], content=updated)
    elif action == "remove":
        needle = old_text or content
        if not needle:
            raise ValueError("old_text or content is required for remove")
        matched = [
            row
            for row in rows
            if needle in str(row["content"]) or needle in str(row["title"])
        ]
        if not matched:
            raise ValueError("text was not found in " + label)
        for row in matched:
            facts.delete_fact(row["id"])
    else:
        raise ValueError("action must be add, patch or remove")
    text = facts.kind_text(kind)
    limit = facts.LIMITS[kind][0]
    return f"{label} ({facts.PURPOSES[kind]}) updated: {len(text)}/{limit} characters"


def clear_memory(target):
    key = str(target or "all").strip().lower()
    if key in ("all", ""):
        count = facts.clear_facts()
        return f"cleared {count} facts"
    if key in ("lessons", "lesson"):
        facts.clear_facts("lesson")
        return "lessons cleared"
    kind = target_key(key)
    facts.clear_facts(kind)
    return f"{key} memory cleared"


def recall_conversations(query, limit=None):
    from extensions import db
    from models import Conversation, Message
    from services.commands import parse_command

    limit = limit or 5
    terms = facts.search_terms(query)[:5]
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


def recall(query, limit=None):
    limit = limit or 5
    words = facts.search_terms(query)
    if not words:
        raise ValueError("query is required")
    lines = []
    matched = facts.search_facts(query, limit=limit)
    if matched:
        lines.append("Saved facts:")
        for row in matched:
            title = f" ({row['title']})" if row["title"] else ""
            snippet = " ".join(str(row["content"]).split())
            if len(snippet) > 360:
                snippet = snippet[:360] + " ..."
            lines.append(f"- #{row['id']} [{row['kind']}{title}] {snippet}")
    try:
        history = recall_conversations(query, limit=limit)
    except ValueError:
        history = "no matching past conversations"
    if history and history != "no matching past conversations":
        lines.append("")
        lines.append("Past conversations:")
        lines.append(history)
    if not lines:
        return "no matching facts or past conversations"
    return "\n".join(lines)
