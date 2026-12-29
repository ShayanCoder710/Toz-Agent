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


def cmd_stats(arg, ctx):
    data = ctx["stats"]()
    lines = [
        ctx["t"]("cmd_stats_title"),
        ctx["t"]("cmd_stats_conversations", count=data["conversations"]),
        ctx["t"]("cmd_stats_messages", count=data["messages"]),
        ctx["t"]("cmd_stats_replies", count=data["assistant_messages"]),
        ctx["t"]("cmd_stats_tokens", count=data["tokens_today"]),
    ]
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
    "stats": cmd_stats,
    "lang": cmd_lang,
    "export": cmd_export,
}


def run_command(name, arg, ctx):
    handler = HANDLERS.get(name)
    if handler is None:
        return None
    return handler(arg, ctx)
