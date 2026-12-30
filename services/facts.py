import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import config

KINDS = ("user", "memory", "lesson")
LIMITS = {
    "user": (config.USER_MAX_CHARS, 60),
    "memory": (config.MEMORY_MAX_CHARS, 80),
    "lesson": (config.LESSON_MAX_CHARS, config.LESSON_MAX_COUNT),
}
PURPOSES = {
    "user": "user profile: preferences, language, style, expectations",
    "memory": "agent notes: environment, conventions, things learned",
    "lesson": "learned lesson: what to do, when and why",
}
ALIASES = {
    "profile": "user",
    "preference": "user",
    "preferences": "user",
    "agent": "memory",
    "notes": "memory",
    "skill": "lesson",
    "skills": "lesson",
    "lessons": "lesson",
}
SCHEMA = """CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL DEFAULT 1,
    kind VARCHAR(16) NOT NULL DEFAULT 'memory',
    title VARCHAR(120) NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    updated_at VARCHAR(40) NOT NULL
)"""
TOOL_NAMES = (
    "run_command",
    "read_file",
    "write_file",
    "edit_file",
    "list_directory",
    "find_files",
    "search_files",
    "fetch_url",
    "web_search",
    "view_image",
    "todo",
    "clarify",
    "memory",
    "lesson",
    "recall",
    "schedule",
    "skill",
    "browser",
    "generate_image",
    "edit_image",
    "generate_speech",
    "generate_video",
    "create_pdf",
    "create_document",
    "read_document",
    "edit_document",
)
TOOL_PATTERN = "|".join(re.escape(name) for name in TOOL_NAMES)
SELF_DESCRIPTION_RE = re.compile(
    r"\b(?:agent|assistant|toz)\s+(?:environment\s+)?"
    r"(?:supports?|can|could|has\s+access|is\s+able|provides?|generates?|produces?|saves?)\b",
    re.I,
)
TOOL_DESCRIPTION_RE = re.compile(
    r"\b(?:the\s+)?[`'\"]?(?:" + TOOL_PATTERN + r")[`'\"]?\s+tool\b"
    r"[^.]{0,80}\b(?:can\s+)?(?:produces?|generates?|saves?|creates?|returns?|supports?|allows?|writes?|reads?)\b",
    re.I,
)
TOOL_USE_RE = re.compile(
    r"\b(?:use|call|run)\s+(?:the\s+)?[`'\"]?(?:" + TOOL_PATTERN + r")[`'\"]?(?:\s+tool)?\b",
    re.I,
)
CAVEAT_RE = re.compile(
    r"\b(?:fail|fails|failed|error|avoid|unless|instead|must|because|but|however|except|prefer|better|although|though|while|bug|issue|fix|trap|wrong|missing|limit|only|never|do\s+not|don't|check|before|after|if)\b",
    re.I,
)
REPORT_PATH_RE = re.compile(
    r"\breport\s+(?:the\s+)?(?:saved\s+)?(?:file\s+)?(?:path|link)\b",
    re.I,
)


def looks_like_self_description(text):
    value = str(text or "")
    return bool(SELF_DESCRIPTION_RE.search(value) or TOOL_DESCRIPTION_RE.search(value))


def looks_trivial_note(text):
    value = str(text or "")
    if looks_like_self_description(value):
        return True
    if CAVEAT_RE.search(value):
        return False
    return bool(TOOL_USE_RE.search(value) or REPORT_PATH_RE.search(value))


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def db_path():
    uri = str(config.SQLALCHEMY_DATABASE_URI or "")
    if not uri.startswith("sqlite:") or ":///" not in uri:
        raise RuntimeError("facts storage needs a SQLite database")
    raw = uri.split(":///", 1)[1]
    if raw.startswith("/"):
        return raw
    return str(Path(raw).resolve())


def connect():
    conn = sqlite3.connect(db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    return conn


def clean_kind(kind):
    key = str(kind or "memory").strip().lower()
    key = ALIASES.get(key, key)
    if key not in KINDS:
        raise ValueError("kind must be user, memory or lesson")
    return key


def clean_title(title):
    return " ".join(str(title or "").split()).strip()[:80]


def clean_content(content):
    return str(content or "").strip()


def list_facts(kind=None):
    with closing(connect()) as conn:
        if kind is not None:
            rows = conn.execute(
                "SELECT id, kind, title, content, created_at, updated_at FROM facts "
                "WHERE kind = ? ORDER BY id",
                (clean_kind(kind),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, kind, title, content, created_at, updated_at FROM facts "
                "ORDER BY CASE kind WHEN 'user' THEN 0 WHEN 'memory' THEN 1 ELSE 2 END, id"
            ).fetchall()
    return [dict(row) for row in rows]


def get_fact(fact_id):
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT id, kind, title, content, created_at, updated_at FROM facts WHERE id = ?",
            (int(fact_id),),
        ).fetchone()
    return dict(row) if row else None


def count_facts(kind=None):
    with closing(connect()) as conn:
        if kind is None:
            return conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
        return conn.execute(
            "SELECT COUNT(*) FROM facts WHERE kind = ?", (clean_kind(kind),)
        ).fetchone()[0]


def _check_budget(conn, kind, content, skip_id=None):
    limit, max_count = LIMITS[kind]
    rows = conn.execute("SELECT id, content FROM facts WHERE kind = ?", (kind,)).fetchall()
    others = [row for row in rows if row["id"] != skip_id]
    if skip_id is None and len(rows) >= max_count:
        raise ValueError(f"{kind} facts are full ({max_count}). Remove one first.")
    total = sum(len(str(row["content"]).strip()) for row in others) + len(content)
    if total > limit:
        raise ValueError(
            f"{kind} facts are full ({total}/{limit} characters). Remove or shorten old facts first."
        )


def add_fact(kind, content, title=""):
    kind = clean_kind(kind)
    content = clean_content(content)
    title = clean_title(title)
    if not content:
        raise ValueError("content is required")
    with closing(connect()) as conn:
        for row in conn.execute("SELECT content FROM facts WHERE kind = ?", (kind,)).fetchall():
            if str(row["content"]).strip().lower() == content.lower():
                raise ValueError("this fact already exists")
        _check_budget(conn, kind, content)
        stamp = now_iso()
        cursor = conn.execute(
            "INSERT INTO facts (user_id, kind, title, content, created_at, updated_at) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            (kind, title, content, stamp, stamp),
        )
        conn.commit()
        return cursor.lastrowid


def update_fact(fact_id, content=None, title=None):
    with closing(connect()) as conn:
        row = conn.execute("SELECT * FROM facts WHERE id = ?", (int(fact_id),)).fetchone()
        if row is None:
            raise ValueError("fact not found")
        kind = row["kind"]
        new_content = str(row["content"]) if content is None else clean_content(content)
        new_title = str(row["title"]) if title is None else clean_title(title)
        if not new_content:
            raise ValueError("content is required")
        for other in conn.execute(
            "SELECT id, content FROM facts WHERE kind = ? AND id != ?", (kind, row["id"])
        ).fetchall():
            if str(other["content"]).strip().lower() == new_content.lower():
                raise ValueError("this fact already exists")
        _check_budget(conn, kind, new_content, skip_id=row["id"])
        conn.execute(
            "UPDATE facts SET title = ?, content = ?, updated_at = ? WHERE id = ?",
            (new_title, new_content, now_iso(), row["id"]),
        )
        conn.commit()
        return get_fact(row["id"])


def delete_fact(fact_id):
    with closing(connect()) as conn:
        cursor = conn.execute("DELETE FROM facts WHERE id = ?", (int(fact_id),))
        conn.commit()
        if cursor.rowcount == 0:
            raise ValueError("fact not found")


def clear_facts(kind=None):
    with closing(connect()) as conn:
        if kind is None:
            cursor = conn.execute("DELETE FROM facts")
        else:
            cursor = conn.execute("DELETE FROM facts WHERE kind = ?", (clean_kind(kind),))
        conn.commit()
        return cursor.rowcount


def kind_text(kind, limit=None):
    rows = list_facts(kind)
    text = "\n".join(str(row["content"]).strip() for row in rows if str(row["content"]).strip())
    if limit and len(text) > limit:
        text = text[:limit].rstrip()
    return text


def search_terms(query):
    words = re.findall(r"[\w\u0600-\u06FF]+", str(query or "").lower())
    return [word for word in words if len(word) >= 2][:8]


def search_facts(query, kind=None, limit=5):
    words = search_terms(query)
    if not words:
        return []
    rows = list_facts(kind)
    scored = []
    for row in rows:
        title = str(row["title"] or "").lower()
        body = str(row["content"] or "").lower()
        text = title + " " + body
        score = 0
        for word in words:
            if word in text:
                score += 1
                if word in title:
                    score += 1
        if score:
            scored.append((score, row))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return [row for _, row in scored[:limit]]


def migrate_files():
    if count_facts() > 0:
        return 0
    directory = Path(config.MEMORY_DIR)
    if not directory.is_dir():
        return 0
    added = 0
    for kind, name in (("memory", "MEMORY.md"), ("user", "USER.md")):
        path = directory / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            text = line.strip().lstrip("-*").strip()
            if not text:
                continue
            try:
                add_fact(kind, text)
                added += 1
            except ValueError:
                pass
        path.rename(path.with_name(path.name + ".imported"))
    lessons = directory / "LESSONS.md"
    if lessons.is_file():
        title = None
        buffer = []
        sections = []
        for line in lessons.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("## "):
                if title is not None and "\n".join(buffer).strip():
                    sections.append((title, "\n".join(buffer).strip()))
                title = line[3:].strip()
                buffer = []
            elif title is not None:
                buffer.append(line)
        if title is not None and "\n".join(buffer).strip():
            sections.append((title, "\n".join(buffer).strip()))
        for title, content in sections:
            try:
                add_fact("lesson", content, title)
                added += 1
            except ValueError:
                pass
        lessons.rename(lessons.with_name(lessons.name + ".imported"))
    return added
