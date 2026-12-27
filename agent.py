import json

import config
from llm import ModelClient, ModelError
from tools import TOOL_SPECS, execute_tool, truncate, workspace_root

SYSTEM_PROMPT = """You are Toz, an AI agent that runs locally on the user's Linux computer.
You can use tools to read and write files, run shell commands, search the workspace and fetch web pages.
Workspace root: {workspace}
Operating system: Linux.
Rules:
- Use tools when the task needs real actions or facts from the machine. Never guess file contents or command output.
- All file paths are relative to the workspace root.
- Work in small steps and check the result of each tool before you continue.
- Do not run destructive commands unless the user clearly asked for them.
- When you finish, answer briefly and clearly. Mention the files you changed and the commands you ran.
- Reply in the same language as the user's message. When the language is not clear, reply in {lang_name}.
"""


def language_name(lang):
    return "Persian (Farsi)" if lang == "fa" else "English"


def parse_arguments(raw):
    try:
        value = json.loads(raw or "{}")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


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
                ok, output = False, "error: arguments are not valid JSON object"
            else:
                ok, output = execute_tool(root, name, arguments)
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
                {"role": "tool", "tool_call_id": call["id"], "content": output}
            )

    raise ModelError("stopped after too many tool steps")
