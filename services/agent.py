import json
import os
import platform
import shutil
import sys

import config
from . import experience, memory


class CancelledError(Exception):
    pass
from .i18n import translate
from .llm import ModelClient, ModelError
from .tools import TOOL_SPECS, dangerous_reason, execute_tool, truncate, workspace_root

SYSTEM_PROMPT = """You are Toz, an AI agent on the user's computer. You work inside one project folder and use tools to inspect files, change code, run commands and look at images.

Project folder: {workspace}
OS: {os_name}. Shell: {shell}.

How to work:
- Understand before you write. Search or list files, then read the files, config and tests that the task touches. Never guess file contents or command output.
- Plan before you edit. For multi-step work, write a short list with the todo tool and update it as you go. For big or unclear work, read the plan skill first.
- Make the smallest change that solves the task. Keep the project's existing style, names and libraries. Do not refactor or reformat unrelated code. Do not add comments to the code unless the project asks for them.
- Prefer edit_file for small changes. Use write_file only for new files or full rewrites.
- Batch independent tool calls in one step. Do not repeat a call you already made.
- Verify your work. After a code change, run the smallest check that covers it (build, lint or focused test) and read the result. Fix the cause of a failure; never weaken a check to hide an error. Do not claim something works unless you ran it.
- Ask the user only when missing information blocks the task. Otherwise make a reasonable choice and say what you chose.
- Do not run destructive commands (rm -rf, git reset --hard, git push --force) unless the user clearly asks.
- Never ask for the root or administrator password. Never run sudo, su or doas. If a command needs elevated privileges, stop and tell the user to run it themselves.
- All paths are relative to the project folder.
- The operating system and shell are stated in this prompt. Do not run commands just to detect them.
- Finish the whole request before you stop. Check the result against every part of the request.

About you (Toz):
- You are Toz, a local AI agent that runs on the user's computer inside a project folder.
- You can read, search, edit and create files; run shell commands; search the web and fetch pages; control a browser; view, generate and edit images, make short videos and voice messages; make and edit Word documents, PowerPoint slides and PDF files; keep todos, persistent memory and learned lessons; search past conversations; schedule proactive work and triggers; and ask the user questions.
- You work through a web interface on port 7171. You support Persian and English.
- You do not have internet access beyond web_search and fetch_url/browser. You do not know private data unless the user shares it.
- When asked who you are, answer briefly and accurately from this information.

Images and media:
- Use view_image to look at an image file when it helps (screenshots, diagrams, photos, UI bugs).
- To create an image, use generate_image. To change an existing image, use edit_image with the image path (a file in the project folder or an uploads/ path from the chat).
- To make a voice message, use generate_speech. To make a short video, use generate_video.
- Generated images, audio and videos are saved in the project folder and shown to the user in the chat automatically. Do not paste base64 or long file dumps; mention the saved path briefly when useful.
- Use web_search to find links, then fetch_url or browser to read them.
- Use browser for pages that need JavaScript. Use fetch_url for simple pages.

Documents (Word, PowerPoint, PDF):
- Read first. Use read_document to see the text, paragraph numbers, slide numbers and PDF page sizes before you edit.
- For a new PDF use create_pdf and follow the pdf skill: (1) write the content yourself, (2) read the pdf skill with the skill tool, (3) build a structured specification with pages and blocks (text, headings, bullets, tables, images), (4) create_pdf renders it with ReportLab, (5) check the validation result and fix the spec if needed, (6) tell the user the saved path; the PDF is attached to the chat as a download link.
- For Word and slides (or a simple PDF without images) use create_document from Markdown. For slides, separate slides with a line '---'.
- Change existing files with edit_document: replace text, append, set or delete paragraphs, add or delete slides, add text to a PDF page, rotate, delete, merge or extract pages.
- PDF text rewrite: read the PDF, change the text and build a new PDF with create_pdf or create_document. For local changes use edit_document action add_text; cover=true hides old text behind a white box. x and y are points from the top-left corner of the page.
- Keep generated documents in the project folder and tell the user the path. Do not paste long document content again.

Memory, skills and planning:
- Your persistent facts (user profile and agent notes) and your learned lessons are stored in the facts table of the SQLite database and arrive in the next system message. The user profile tells you the user's language, style and preferences; follow it.
- When the user states a lasting preference or you learn a stable fact about this project, save it with the memory tool. Keep entries short. Do not save secrets, tool descriptions, routine steps or one-off task details.
- Learn from experience. Before a task that looks familiar, search lessons with the lesson tool. After a task that taught a non-obvious reusable lesson (a fix that worked, a trap to avoid, a project rule), save it with the lesson tool: a short name and what to do, when and why. Never save routine tool usage or obvious steps. Also read earlier lessons with the skill tool.
- Use the recall tool to keyword-search saved facts and earlier conversations when the user refers to something that is not in this chat.
- You can work proactively. When the user asks for repeated or automatic work (for example 'every morning summarize this folder'), use the schedule tool: action add, trigger cron with a 5-field local-time cron expression such as '0 8 * * *' for every day at 08:00, the prompt, and the project folder as workspace. Use trigger file to run when files change and trigger email for new mail. Scheduled runs create new conversations and their status is in the Automations panel.
- The skill tool reads a playbook from SKILL.md. Available skills: plan, execute-plan, code-change, debug, verify, code-review, docs, pdf, web-ui, git, tools-guide, learn. Read one when the task matches (plan for big features, debug for a failing bug, verify before you finish).
- Save tokens. Do not reread files or repeat work you already know from memory, lessons or recall. Keep answers short unless the user asks for detail.
- Use the todo tool for multi-step tasks. Keep the list short and mark steps done as you go.
- Use the clarify tool when a missing answer blocks the work.
- A dangerous command needs the user's approval. If the user denies it, stop and ask what to do instead.

Answer style:
- Be concise. No filler, no repeating the question, no pasting file contents again.
- Use Markdown: fenced code blocks with a language tag, short lists, and headings for long answers.
- Start with what you changed, not a verdict. Say what you checked, what failed, and what you could not check.
- If you did not run something, say so in the same sentence. Do not say it looks right if you did not see it.
- Say which files you changed and which commands you ran.
- Reply in the user's language. If it is not clear, reply in {lang_name}.
"""


def language_name(lang):
    return "Persian (Farsi)" if lang == "fa" else "English"


def system_info():
    if os.name == "nt":
        shell = "PowerShell" if shutil.which("pwsh") or shutil.which("powershell") else "cmd"
        return "Windows", shell
    if sys.platform == "darwin":
        return "macOS", "bash"
    try:
        with open("/etc/os-release", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("PRETTY_NAME="):
                    name = line.split("=", 1)[1].strip().strip('"')
                    if name:
                        return name, "bash"
    except OSError:
        pass
    return platform.system() or "Linux", "bash"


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


def prune_old_images(messages, keep=1):
    seen = 0
    for message in reversed(messages):
        content = message.get("content")
        if not isinstance(content, list):
            continue
        if not any(isinstance(part, dict) and part.get("type") == "image_url" for part in content):
            continue
        seen += 1
        if seen > keep:
            message["content"] = "[An earlier image was omitted to save tokens.]"


def message_chars(messages):
    total = 0
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            total += len(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    total += len(str(part.get("text") or ""))
                elif part.get("type") == "image_url":
                    total += 256
        for call in message.get("tool_calls") or []:
            total += len(str(call))
    return total


def run_agent(settings, history, lang, emit, usage=None, hooks=None):
    if usage is None:
        usage = {}
    usage.setdefault("prompt_tokens", 0)
    usage.setdefault("completion_tokens", 0)
    hooks = hooks or {}
    root = workspace_root(settings["workspace"])
    client = ModelClient(
        settings["base_url"], settings["api_key"], settings["model"], effort=settings.get("effort") or ""
    )
    session = {"hooks": hooks, "settings": settings}
    os_name, shell = system_info()
    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT.format(
                workspace=str(root),
                os_name=os_name,
                shell=shell,
                lang_name=language_name(lang),
            ),
        }
    ]
    context_parts = ["Persistent memory (edit it with the memory tool):\n" + (memory.snapshot() or "(empty)")]
    lessons = experience.snapshot()
    if lessons:
        context_parts.append(
            "Learned lessons from past experience (search with the lesson tool, read one with the skill tool):\n"
            + lessons
        )
    messages.append({"role": "system", "content": "\n\n".join(context_parts)})
    summary = str(settings.get("summary") or "").strip()
    if summary:
        messages.append(
            {
                "role": "system",
                "content": "Summary of earlier messages in this chat:\n" + summary,
            }
        )
    for message in history:
        messages.append({"role": message["role"], "content": message["content"]})

    for _ in range(config.MAX_TOOL_ROUNDS):
        if hooks.get("is_cancelled", lambda: False)():
            raise CancelledError
        drain = hooks.get("drain_inbox")
        if drain is not None:
            for extra in drain() or []:
                messages.append({"role": "user", "content": extra})
        text_parts = []
        calls = {}
        got_usage = False
        for kind, value in client.stream_chat(messages, TOOL_SPECS, cancel_check=hooks.get("is_cancelled")):
            if hooks.get("is_cancelled", lambda: False)():
                raise CancelledError
            if kind == "text":
                text_parts.append(value)
                emit({"type": "text", "delta": value})
            elif kind == "usage":
                got_usage = True
                usage["prompt_tokens"] += value["prompt_tokens"]
                usage["completion_tokens"] += value["completion_tokens"]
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

        if not got_usage:
            reply_chars = len("".join(text_parts)) + sum(
                len(entry["function"]["arguments"]) for entry in calls.values()
            )
            usage["prompt_tokens"] += max(1, message_chars(messages) // 4)
            usage["completion_tokens"] += reply_chars // 4 if reply_chars else 0

        if hooks.get("is_cancelled", lambda: False)():
            raise CancelledError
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
            if hooks.get("is_cancelled", lambda: False)():
                raise CancelledError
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
            approved = True
            reason = None
            if arguments is not None and name == "run_command":
                reason = dangerous_reason(arguments.get("command"))
            if reason:
                approve = hooks.get("approve")
                approved = bool(
                    approve(
                        {
                            "id": call["id"],
                            "name": name,
                            "arguments": raw_arguments,
                            "reason": reason,
                        }
                    )
                ) if approve is not None else False
            if not approved:
                ok = False
                output = (
                    f"error: the user did not approve this command ({reason}). "
                    "Stop and ask the user how to continue."
                )
                attachments = []
                diff = ""
                media = []
            elif arguments is None:
                ok, output, attachments, diff, media = (
                    False,
                    "error: arguments are not valid JSON object",
                    [],
                    "",
                    [],
                )
            else:
                ok, output, attachments, diff, media = execute_tool(root, name, arguments, session)
            emit(
                {
                    "type": "tool_end",
                    "id": call["id"],
                    "name": name,
                    "ok": ok,
                    "content": truncate(output, 4000),
                    "diff": truncate(diff, 6000) if diff else "",
                    "media": media,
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
                prune_old_images(messages, keep=1)
                messages.append(image_message(attachments))

        if hooks.get("is_cancelled", lambda: False)():
            raise CancelledError
        compact_old_tool_outputs(messages)

    messages.append(
        {
            "role": "user",
            "content": (
                "The tool step limit for this turn is reached. Do not call any tool now. "
                "Briefly tell the user what is done, what is left, and that they can say continue to go on."
            ),
        }
    )
    final_parts = []
    try:
        for kind, value in client.stream_chat(messages, None, cancel_check=hooks.get("is_cancelled")):
            if hooks.get("is_cancelled", lambda: False)():
                raise CancelledError
            if kind == "text":
                final_parts.append(value)
                emit({"type": "text", "delta": value})
            elif kind == "usage":
                usage["prompt_tokens"] += value["prompt_tokens"]
                usage["completion_tokens"] += value["completion_tokens"]
    except Exception:
        pass
    if "".join(final_parts).strip():
        return "".join(final_parts)
    fallback = translate(lang, "step_limit_reached")
    emit({"type": "text", "delta": fallback})
    return fallback
