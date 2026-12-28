from pathlib import Path

from . import config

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
