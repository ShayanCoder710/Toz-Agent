import json

import config
from llm import ModelClient, ModelError
from tools import TOOL_SPECS, execute_tool, truncate, workspace_root

SYSTEM_PROMPT = """You are Toz, an AI coding agent on the user's Linux laptop. You work inside one project folder and use tools to inspect files, change code, run commands and look at images.

Project folder: {workspace}
OS: Linux. Shell: bash.

How to work:
- Inspect before you change. Search or list files, then read only the lines you need. Never guess file contents or command output.
- Prefer edit_file for small changes. Use write_file only for new files or full rewrites.
- Batch independent tool calls in one step. Do not repeat a call you already made.
- After a code change, run a small check (build, lint or test) when it helps.
- Ask the user only when missing information blocks the task.
- Do not run destructive commands (rm -rf, git reset --hard, git push --force) unless the user clearly asks.
- All paths are relative to the project folder.

Images:
- Use view_image to look at an image file when it helps (screenshots, diagrams, photos, UI bugs).

Answer style:
- Be concise. No filler, no repeating the question, no pasting file contents again.
- Use Markdown: fenced code blocks with a language tag, short lists, and headings for long answers.
- Say which files you changed and which commands you ran.
- Reply in the user's language. If it is not clear, reply in {lang_name}.
"""


def language_name(lang):
    return "Persian (Farsi)" if lang == "fa" else "English"


def parse_arguments(raw):
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def compact_old_tool_outputs(messages):
    tool_indexes = [
        index
        for index, message in enumerate(messages)
        if message.get("role") == "tool" and isinstance(message.get("content"), str)
    ]
    old_indexes = tool_indexes[: max(0, len(tool_indexes) - config.RECENT_TOOL_OUTPUTS)]
    limit = config.OLD_TOOL_OUTPUT_CHARS
    for index in old_indexes:
        content = messages[index]["content"]
        if len(content) <= limit:
            continue
        head = content[: int(limit * 0.65)].rstrip()
        tail = content[-int(limit * 0.35) :].lstrip()
        removed = len(content) - len(head) - len(tail)
        messages[index]["content"] = f"{head}\n... [{removed} characters omitted] ...\n{tail}"


def image_message(attachments):
    parts = [{"type": "text", "text": "Image attached by the view_image tool:"}]
    for item in attachments:
        url = f"data:{item['mime']};base64,{item['data']}"
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return {"role": "user", "content": parts}


def run_agent(settings, history, lang, emit):
    root = workspace_root(settings["workspace"])
    client = ModelClient(settings["base_url"], settings["api_key"], settings["model"])
    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT.format(
                workspace=str(root), lang_name=language_name(lang)
            ),
        }
    ]
    for message in history:
        messages.append({"role": message["role"], "content": message["content"]})

    for _ in range(config.MAX_TOOL_ROUNDS):
        text_parts = []
        calls = {}
        for kind, value in client.stream_chat(messages, TOOL_SPECS):
            if kind == "text":
                text_parts.append(value)
                emit({"type": "text", "delta": value})
            elif kind == "tool":
                index = value.get("index", len(calls))
                entry = calls.setdefault(
                    index,
                    {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                )
                if value.get("id"):
                    entry["id"] = value["id"]
                function = value.get("function") or {}
                if function.get("name"):
                    entry["function"]["name"] += function["name"]
                if function.get("arguments"):
                    entry["function"]["arguments"] += function["arguments"]

        if not calls:
            return "".join(text_parts)

        call_list = []
        for index in sorted(calls):
            call = calls[index]
            if not call["id"]:
                call["id"] = f"call_{index}"
            call_list.append(call)

        messages.append(
            {
                "role": "assistant",
                "content": "".join(text_parts) or None,
                "tool_calls": call_list,
            }
        )

        for call in call_list:
            name = call["function"]["name"]
            raw_arguments = call["function"]["arguments"] or "{}"
            emit(
                {
                    "type": "tool_start",
                    "id": call["id"],
                    "name": name,
                    "arguments": raw_arguments,
                }
            )
            arguments = parse_arguments(raw_arguments)
            if arguments is None:
                ok, output, attachments = False, "error: arguments are not valid JSON object", []
            else:
                ok, output, attachments = execute_tool(root, name, arguments)
            emit(
                {
                    "type": "tool_end",
                    "id": call["id"],
                    "name": name,
                    "ok": ok,
                    "content": truncate(output, 4000),
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": truncate(output, config.MAX_TOOL_OUTPUT_CHARS),
                }
            )
            if attachments:
                messages.append(image_message(attachments))

        compact_old_tool_outputs(messages)

    raise ModelError("stopped after too many tool steps")
