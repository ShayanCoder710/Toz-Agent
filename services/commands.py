from . import facts
from .llm import ModelClient
from .tools import TOOL_SPECS

COMMAND_INFO = [
    ("help", "cmd_help"),
    ("models", "cmd_models"),
    ("model", "cmd_model"),
    ("status", "cmd_status"),
    ("tools", "cmd_tools"),
    ("workspace", "cmd_workspace"),
    ("clear", "cmd_clear"),
    ("compact", "cmd_compact"),
    ("memory", "cmd_memory"),
    ("facts", "cmd_facts"),
    ("stats", "cmd_stats"),
    ("lang", "cmd_lang"),
    ("export", "cmd_export"),
]

COMMAND_NAMES = {name for name, _ in COMMAND_INFO}


def parse_command(text):
    value = (text or "").strip()
    if not value.startswith("/"):
        return None
    head, _, rest = value[1:].partition(" ")
    name = head.lower()
    if name not in COMMAND_NAMES:
        return None
    return name, rest.strip()


def cmd_help(arg, ctx):
    lines = [ctx["t"]("cmd_help_title")]
    for _, key in COMMAND_INFO:
        lines.append(f"  {ctx['t'](key)}")
    lines.append(f"  /q — {ctx['t']('cmd_q')}")
    lines.append("")
    lines.append(ctx["t"]("cmd_help_foot"))
    return "\n".join(lines)


def cmd_models(arg, ctx):
    settings = ctx["settings"]
    if not settings["base_url"]:
        return ctx["t"]("models_need_url")
    client = ModelClient(settings["base_url"], settings["api_key"], "")
    models = client.list_models()
    if not models:
        return ctx["t"]("cmd_models_empty")
    lines = [ctx["t"]("cmd_models_title", count=len(models))]
    for name in models:
        mark = " *" if name == settings["model"] else ""
        lines.append(f"  {name}{mark}")
    return "\n".join(lines)


def cmd_model(arg, ctx):
    settings = ctx["settings"]
    if not arg:
        if settings["model"]:
            return ctx["t"]("cmd_model_current", name=settings["model"])
        return ctx["t"]("cmd_model_usage")
    ctx["save"]({"model": arg[:200]})
    return ctx["t"]("cmd_model_set", name=arg[:200])


def cmd_status(arg, ctx):
    settings = ctx["settings"]
    lines = [
        ctx["t"]("cmd_status_title"),
        ctx["t"]("cmd_status_base_url", value=settings["base_url"] or "-"),
        ctx["t"]("cmd_status_model", value=settings["model"] or "-"),
        ctx["t"]("cmd_status_api_key", value=ctx["t"]("cmd_status_set") if settings["api_key"] else ctx["t"]("cmd_status_unset")),
        ctx["t"]("cmd_status_workspace", value=settings["workspace"]),
        ctx["t"]("cmd_status_messages", count=ctx["message_count"]()),
        ctx["t"]("cmd_status_tokens_history", count=ctx["conversation_tokens"]()),
        ctx["t"](
            "cmd_status_compacted",
            value=ctx["t"]("cmd_status_yes") if ctx["is_compacted"]() else ctx["t"]("cmd_status_no"),
        ),
        ctx["t"]("cmd_status_tools", count=len(TOOL_SPECS)),
    ]
    return "\n".join(lines)


def cmd_tools(arg, ctx):
    lines = [ctx["t"]("cmd_tools_title")]
    for spec in TOOL_SPECS:
        function = spec["function"]
        lines.append(f"  {function['name']}: {function['description']}")
    return "\n".join(lines)


def cmd_workspace(arg, ctx):
    settings = ctx["settings"]
    if not arg:
        return ctx["t"]("cmd_workspace_current", path=settings["workspace"])
    saved = ctx["set_workspace"](arg)
    return ctx["t"]("cmd_workspace_set", path=saved["workspace"])


def cmd_clear(arg, ctx):
    removed = ctx["clear_messages"]()
    return ctx["t"]("cmd_clear_done", count=removed)


def cmd_compact(arg, ctx):
    count = ctx["compact"]()
    if not count:
        return ctx["t"]("cmd_compact_nothing")
    return ctx["t"]("cmd_compact_done", count=count)


def cmd_memory(arg, ctx):
    parts = (arg or "").split()
    action = parts[0].lower() if parts else ""
    t = ctx["t"]
    if action in ("clear", "forget", "reset"):
        target = parts[1].lower() if len(parts) > 1 else "all"
        if target not in ("user", "memory", "lessons", "all"):
            return t("cmd_memory_usage")
        ctx["clear_memory"](target)
        return t("cmd_memory_cleared", target=target)
    info = ctx["memory_info"]()
    lines = [
        t("cmd_memory_title"),
        t("cmd_memory_user"),
        info["user"] or t("cmd_memory_empty"),
        "",
        t("cmd_memory_agent"),
        info["memory"] or t("cmd_memory_empty"),
        "",
        t("cmd_memory_lessons", count=len(info["lessons"])),
    ]
    for name in info["lessons"][:20]:
        lines.append(f"  - {name}")
    lines.append("")
    lines.append(t("cmd_memory_foot"))
    return "\n".join(lines)


def cmd_facts(arg, ctx):
    t = ctx["t"]
    text = (arg or "").strip()
    parts = text.split(None, 2)
    action = parts[0].lower() if parts else "list"
    try:
        if action in ("add", "new"):
            if len(parts) < 3:
                return t("cmd_facts_usage")
            kind = parts[1].lower()
            content = parts[2]
            title = ""
            if kind in ("lesson", "lessons", "skill"):
                title = " ".join(content.split()[:5])[:60]
            fact_id = facts.add_fact(kind, content, title)
            return t("cmd_facts_added", id=fact_id)
        if action in ("edit", "update"):
            if len(parts) < 3 or not parts[1].isdigit():
                return t("cmd_facts_usage")
            facts.update_fact(int(parts[1]), content=parts[2])
            return t("cmd_facts_updated", id=parts[1])
        if action in ("delete", "remove", "del"):
            if len(parts) < 2 or not parts[1].isdigit():
                return t("cmd_facts_usage")
            facts.delete_fact(int(parts[1]))
            return t("cmd_facts_deleted", id=parts[1])
        if action == "search":
            query = text[len(parts[0]) :].strip()
            rows = facts.search_facts(query, limit=8)
            if not rows:
                return t("cmd_facts_search_empty")
            lines = [t("cmd_facts_search_title", query=query)]
            for row in rows:
                snippet = " ".join(str(row["content"]).split())[:200]
                title = f" ({row['title']})" if row["title"] else ""
                lines.append(f"  #{row['id']} [{row['kind']}{title}] {snippet}")
            return "\n".join(lines)
        if action not in ("list", "show"):
            return t("cmd_facts_usage")
        rows = facts.list_facts()
        if not rows:
            return t("cmd_facts_empty")
        lines = [t("cmd_facts_title", count=len(rows))]
        for row in rows:
            snippet = " ".join(str(row["content"]).split())
            if len(snippet) > 220:
                snippet = snippet[:220] + "..."
            title = f" ({row['title']})" if row["title"] else ""
            lines.append(f"  #{row['id']} [{row['kind']}{title}] {snippet}")
        lines.append("")
        lines.append(t("cmd_facts_foot"))
        return "\n".join(lines)
    except ValueError as exc:
        return t("command_failed", error=str(exc))


def cmd_stats(arg, ctx):
    data = ctx["stats"]()
    t = ctx["t"]
    avg = data.get("avg_tokens_reply_week")
    prev = data.get("avg_tokens_reply_prev")
    lines = [
        t("cmd_stats_title"),
        t("cmd_stats_conversations", count=data["conversations"]),
        t("cmd_stats_messages", count=data["messages"]),
        t("cmd_stats_replies", count=data["assistant_messages"]),
        t("cmd_stats_tokens", count=data["tokens_today"]),
        t("cmd_stats_avg", count=avg if avg is not None else "-"),
    ]
    if avg is not None and prev:
        change = round((avg - prev) / prev * 100)
        if change < 0:
            lines.append(t("cmd_stats_trend_down", percent=abs(change)))
        elif change > 0:
            lines.append(t("cmd_stats_trend_up", percent=change))
        else:
            lines.append(t("cmd_stats_trend_same"))
    elif avg is not None:
        lines.append(t("cmd_stats_trend_none"))
    lines.append(t("cmd_stats_lessons", count=data.get("lessons", 0)))
    return "\n".join(lines)


def cmd_lang(arg, ctx):
    code = arg.lower()
    if code not in ("fa", "en"):
        return ctx["t"]("cmd_lang_usage")
    ctx["set_lang"](code)
    return ctx["t"]("cmd_lang_set")


def cmd_export(arg, ctx):
    path = ctx["export"]()
    if not path:
        return ctx["t"]("cmd_export_empty")
    return ctx["t"]("cmd_export_done", path=path)


HANDLERS = {
    "help": cmd_help,
    "models": cmd_models,
    "model": cmd_model,
    "status": cmd_status,
    "tools": cmd_tools,
    "workspace": cmd_workspace,
    "clear": cmd_clear,
    "compact": cmd_compact,
    "memory": cmd_memory,
    "facts": cmd_facts,
    "stats": cmd_stats,
    "lang": cmd_lang,
    "export": cmd_export,
}


def run_command(name, arg, ctx):
    handler = HANDLERS.get(name)
    if handler is None:
        return None
    return handler(arg, ctx)
