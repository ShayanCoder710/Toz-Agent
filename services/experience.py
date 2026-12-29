import re
from pathlib import Path

import config

FILE_NAME = "LESSONS.md"


def lesson_path():
    path = Path(config.MEMORY_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path / FILE_NAME


def parse_lessons(text):
    items = []
    name = None
    lines = []
    for line in (text or "").splitlines():
        if line.startswith("## "):
            if name is not None:
                items.append({"name": name, "content": "\n".join(lines).strip()})
            name = line[3:].strip()
            lines = []
        elif name is not None:
            lines.append(line)
    if name is not None:
        items.append({"name": name, "content": "\n".join(lines).strip()})
    return [item for item in items if item["name"] and item["content"]]


def format_lessons(items):
    if not items:
        return ""
    parts = []
    for item in items:
        parts.append(f"## {item['name']}\n{item['content'].strip()}")
    return "\n\n".join(parts) + "\n"


def read_lessons():
    path = lesson_path()
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def list_lessons():
    return parse_lessons(read_lessons())


def lesson_titles():
    return [item["name"] for item in list_lessons()]


def clean_name(value):
    name = " ".join(str(value or "").split()).strip("# ").strip()
    if not name:
        raise ValueError("name is required")
    return name[:80]


def save_lesson(name, content):
    name = clean_name(name)
    content = str(content or "").strip()
    if len(content) < config.LESSON_MIN_CHARS:
        raise ValueError(f"content is too short (at least {config.LESSON_MIN_CHARS} characters)")
    if len(content) > 1500:
        content = content[:1500].rstrip()
    items = list_lessons()
    found = False
    for item in items:
        if item["name"].lower() == name.lower():
            item["name"] = name
            item["content"] = content
            found = True
            break
    if not found:
        if len(items) >= config.LESSON_MAX_COUNT:
            raise ValueError(
                f"the lesson list is full ({config.LESSON_MAX_COUNT} lessons). Remove one first."
            )
        items.append({"name": name, "content": content})
    text = "# Learned lessons\n\n" + format_lessons(items)
    if len(text) > config.LESSON_MAX_CHARS:
        raise ValueError(
            f"lessons are full ({len(text)}/{config.LESSON_MAX_CHARS} characters). "
            "Shorten or remove old lessons first."
        )
    lesson_path().write_text(text, encoding="utf-8")
    return f"lesson saved: {name} ({len(items)}/{config.LESSON_MAX_COUNT})"


def remove_lesson(name):
    key = clean_name(name).lower()
    items = list_lessons()
    kept = [item for item in items if item["name"].lower() != key]
    if len(kept) == len(items):
        raise ValueError(f"lesson not found: {name}")
    lesson_path().write_text("# Learned lessons\n\n" + format_lessons(kept), encoding="utf-8")
    return f"lesson removed: {name}"


def search_lessons(query, limit=3):
    terms = [
        term
        for term in re.findall(r"[\w\u0600-\u06FF]+", str(query or "").lower())
        if len(term) >= 2
    ]
    items = list_lessons()
    if not terms:
        return items[:limit]
    scored = []
    for item in items:
        haystack = (item["name"] + "\n" + item["content"]).lower()
        score = sum(1 for term in terms if term in haystack)
        if score:
            scored.append((score, item))
    scored.sort(key=lambda pair: -pair[0])
    return [item for _, item in scored[:limit]]


def snapshot(limit=None):
    limit = limit or config.LESSON_IN_PROMPT_CHARS
    text = read_lessons().strip()
    if not text:
        return ""
    if len(text) > limit:
        text = text[:limit].rstrip() + "\n..."
    return text
