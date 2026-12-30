import json
import re

import config
from . import experience, memory
from .llm import ModelClient

EMPTY_RESULT = {"user": False, "memory": False, "lessons": []}

REFLECTION_PROMPT = """You review one finished agent turn and decide whether anything is truly worth remembering long term. Most turns have nothing worth saving; reply {} when unsure.
Reply with strict JSON only, no markdown:
{"user": "", "memory": "", "lessons": [{"name": "", "content": ""}]}

Rules:
- "user": only a stable preference, habit, language or personal fact the user stated about themselves. Empty if none.
- "memory": only a lasting fact about the user's own project, codebase, environment or conventions that will matter in future sessions. Empty if none.
- "lessons": at most one non-obvious reusable lesson from a real mistake, fix or project-specific trap that should change future behavior. Name 2 to 5 words; content says what to do, when and why in one or two sentences. Empty list if none.
- Never save descriptions of Toz tools, features or capabilities, routine steps for using a tool, generic how-to advice, what the assistant just did, one-off task output, temporary state, obvious facts, already saved notes or secrets (keys, passwords, tokens).
- Keep every text short. Omit fields with nothing to save."""


def build_messages(user_text, reply_text, tools, existing_user, existing_memory, lesson_names):
    data = (
        "Existing user profile:\n"
        + (existing_user.strip() or "(empty)")
        + "\n\nExisting agent memory:\n"
        + (existing_memory.strip() or "(empty)")
        + "\n\nExisting lesson names: "
        + (", ".join(lesson_names) or "(none)")
        + "\n\nTurn:\nUser: "
        + str(user_text or "")[:1200]
        + "\nTool calls: "
        + (", ".join(tools) or "none")
        + "\nAssistant: "
        + str(reply_text or "")[:1200]
    )
    return [
        {"role": "system", "content": REFLECTION_PROMPT},
        {"role": "user", "content": data},
    ]


def parse_reflection(text):
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end <= start:
        return {}
    try:
        data = json.loads(raw[start : end + 1])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def clean_text(value, limit=400):
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split()).strip()
    return text[:limit]


def apply_learning(data):
    result = {"user": False, "memory": False, "lessons": []}
    if not isinstance(data, dict):
        return result
    for target in ("user", "memory"):
        text = clean_text(data.get(target))
        if not text:
            continue
        current = memory.read_memory(target)
        if text.lower() in current.lower():
            continue
        try:
            memory.manage_memory(target, "add", text)
            result[target] = True
        except ValueError:
            continue
    lessons = data.get("lessons")
    if isinstance(lessons, dict):
        lessons = [lessons]
    if isinstance(lessons, list):
        for item in lessons[:1]:
            if not isinstance(item, dict):
                continue
            name = clean_text(item.get("name"), 60)
            content = str(item.get("content") or "").strip()[:1500]
            if not name or len(content) < config.LESSON_MIN_CHARS:
                continue
            existing = {row["name"].lower(): row["content"] for row in experience.list_lessons()}
            if name.lower() in existing and existing[name.lower()].strip() == content.strip():
                continue
            try:
                experience.save_lesson(name, content)
                result["lessons"].append(name)
            except ValueError:
                continue
    return result


def review_turn(settings, user_text, reply_text, tools):
    if not config.LEARN_ENABLED:
        return dict(EMPTY_RESULT)
    if not settings.get("base_url") or not settings.get("model"):
        return dict(EMPTY_RESULT)
    if not str(reply_text or "").strip():
        return dict(EMPTY_RESULT)
    client = ModelClient(settings["base_url"], settings["api_key"], settings["model"], effort="")
    messages = build_messages(
        user_text,
        reply_text,
        tools,
        memory.read_memory("user"),
        memory.read_memory("memory"),
        experience.lesson_titles(),
    )
    try:
        raw = client.complete(messages, max_tokens=config.REFLECTION_MAX_TOKENS)
    except Exception:
        return dict(EMPTY_RESULT)
    return apply_learning(parse_reflection(raw))
