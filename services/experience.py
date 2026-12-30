import config
from . import facts


def clean_name(value):
    name = " ".join(str(value or "").split()).strip("# ").strip()
    if not name:
        raise ValueError("name is required")
    return name[:80]


def list_lessons():
    return [
        {
            "id": row["id"],
            "name": row["title"] or f"lesson-{row['id']}",
            "content": row["content"],
            "updated_at": row["updated_at"],
        }
        for row in facts.list_facts("lesson")
    ]


def lesson_titles():
    return [item["name"] for item in list_lessons()]


def save_lesson(name, content):
    name = clean_name(name)
    content = str(content or "").strip()
    if len(content) < config.LESSON_MIN_CHARS:
        raise ValueError(f"content is too short (at least {config.LESSON_MIN_CHARS} characters)")
    if facts.looks_trivial_note(content):
        raise ValueError("this lesson is too obvious to save")
    if len(content) > 1500:
        content = content[:1500].rstrip()
    existing = next(
        (
            row
            for row in facts.list_facts("lesson")
            if (row["title"] or "").lower() == name.lower()
        ),
        None,
    )
    if existing is not None:
        facts.update_fact(existing["id"], content=content, title=name)
    else:
        facts.add_fact("lesson", content, title=name)
    return f"lesson saved: {name} ({len(list_lessons())}/{config.LESSON_MAX_COUNT})"


def remove_lesson(name):
    key = clean_name(name).lower()
    existing = next(
        (
            row
            for row in facts.list_facts("lesson")
            if (row["title"] or "").lower() == key
        ),
        None,
    )
    if existing is None:
        raise ValueError(f"lesson not found: {name}")
    facts.delete_fact(existing["id"])
    return f"lesson removed: {name}"


def search_lessons(query, limit=3):
    if not facts.search_terms(query):
        return list_lessons()[:limit]
    rows = facts.search_facts(query, kind="lesson", limit=limit)
    return [
        {
            "id": row["id"],
            "name": row["title"] or f"lesson-{row['id']}",
            "content": row["content"],
        }
        for row in rows
    ]


def snapshot(limit=None):
    limit = limit or config.LESSON_IN_PROMPT_CHARS
    parts = []
    for item in list_lessons():
        parts.append(f"## {item['name']}\n{item['content'].strip()}")
    text = "\n\n".join(parts).strip()
    if not text:
        return ""
    if len(text) > limit:
        text = text[:limit].rstrip() + "\n..."
    return text
