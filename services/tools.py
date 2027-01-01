import base64
import difflib
import fnmatch
import html
import inspect
import json
import os
import re
import shutil
import signal
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, List, Optional

import config
from . import documents
from . import experience
from . import media
from . import memory


class ToolError(Exception):
    pass


SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "instance", "model"}
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
MAX_READ_BYTES = 200_000
MAX_SEARCH_BYTES = 1_000_000
MAX_FETCH_BYTES = 2_000_000

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a shell command in the project folder. Returns stdout, stderr and exit code.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command."},
                    "timeout": {
                        "type": "integer",
                        "description": f"Timeout in seconds (max {config.TOOL_TIMEOUT}).",
                    },
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file with line numbers. Read a range for large files.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path."},
                    "start_line": {"type": "integer", "description": "First line (1-based)."},
                    "end_line": {"type": "integer", "description": "Last line."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file with the full content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path."},
                    "content": {"type": "string", "description": "Full file content."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace exact text in a file. Use edits for several changes in one call. Each old_text must match exactly once unless replace_all is true.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path."},
                    "old_text": {"type": "string", "description": "Exact text to replace."},
                    "new_text": {"type": "string", "description": "Replacement text."},
                    "replace_all": {"type": "boolean", "description": "Replace every match of old_text."},
                    "edits": {
                        "type": "array",
                        "description": "Several edits applied in order.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "old_text": {"type": "string"},
                                "new_text": {"type": "string"},
                                "replace_all": {"type": "boolean"},
                            },
                            "required": ["old_text", "new_text"],
                        },
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List files and folders in one directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path. Defaults to project folder."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_files",
            "description": "Find files by glob pattern, for example *.py or src/**/*.ts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Glob pattern."},
                    "path": {"type": "string", "description": "Directory to search. Defaults to project folder."},
                    "max_results": {"type": "integer", "description": "Max results (default 100)."},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Search file contents with a regular expression and return matching lines.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regular expression."},
                    "path": {"type": "string", "description": "Directory to search. Defaults to project folder."},
                    "glob": {"type": "string", "description": "File name filter such as *.py."},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_url",
            "description": "Download a web page or URL and return its text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "URL to fetch."},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web and return result titles, links and short snippets. Use fetch_url on a link to read the full page.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search words."},
                    "max_results": {"type": "integer", "description": "Number of results (default 5, max 10)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "view_image",
            "description": "Look at an image file (png, jpg, gif, webp). The image is attached to the conversation so you can see it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Image path."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "todo",
            "description": "Plan and track multi-step work. Use action set with the full list to replace it, or list to read it. Keep it short.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["set", "list"], "description": "set replaces the list, list reads it."},
                    "todos": {
                        "type": "array",
                        "description": "Full task list for action set.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string", "description": "Task text."},
                                "status": {"type": "string", "enum": ["pending", "in_progress", "done"]},
                            },
                            "required": ["text"],
                        },
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clarify",
            "description": "Ask the user a question when a missing answer blocks the work. Waits for the user's reply.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "Short, clear question."},
                    "options": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional answer choices.",
                    },
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory",
            "description": "Save or edit persistent notes. target memory is for project and environment facts; target user is for user preferences. Actions: add, patch, remove.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "enum": ["memory", "user"]},
                    "action": {"type": "string", "enum": ["add", "patch", "remove"]},
                    "content": {"type": "string", "description": "New text for add or patch."},
                    "old_text": {"type": "string", "description": "Existing text for patch or remove."},
                },
                "required": ["target", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lesson",
            "description": "Save, read, search or remove learned lessons from experience (procedures that worked or mistakes to avoid). Before a familiar task, search lessons; after a task that taught something reusable, save a short lesson. Actions: save, remove, search, list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["save", "remove", "search", "list"], "description": "save adds or updates a lesson, remove deletes it, search finds lessons, list shows names."},
                    "name": {"type": "string", "description": "Short lesson name for save or remove."},
                    "content": {"type": "string", "description": "What to do, when and why. Required for save."},
                    "query": {"type": "string", "description": "Words to look for in search."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall",
            "description": "Keyword search over saved facts (user profile, agent notes, lessons) and past conversations for details that are not in the current chat. Returns short matching snippets with fact ids.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Words to look for."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "skill",
            "description": "Read the agent skill guide. Call without name for the whole file, or with a skill name such as code-change or debug.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Skill section name."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "browser",
            "description": "Open a web page in a real headless browser (Chromium), run simple steps (click, fill, press, wait, goto, text), read the visible text and optionally save a screenshot.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Page URL to open."},
                    "steps": {
                        "type": "array",
                        "description": "Actions after the page loads, in order.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "action": {"type": "string", "enum": ["goto", "click", "fill", "press", "wait", "text"]},
                                "selector": {"type": "string", "description": "CSS selector."},
                                "value": {"type": "string", "description": "Value, URL, key or milliseconds."},
                            },
                            "required": ["action"],
                        },
                    },
                    "screenshot": {"type": "boolean", "description": "Save a screenshot of the final page."},
                    "path": {"type": "string", "description": "Screenshot path. Defaults to generated/browser-<time>.png."},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (max 180)."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_image",
            "description": "Generate an image from a text prompt with the configured image model. Saves it in the project folder and shows it in the chat. To change an existing image, use edit_image.",
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "What to draw."},
                    "path": {"type": "string", "description": "Output file path. Defaults to generated/image-<time>.png."},
                    "size": {"type": "string", "description": "Image size such as 1024x1024."},
                    "model": {"type": "string", "description": "Image model name. Optional."},
                },
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_image",
            "description": "Edit an existing image with a text prompt using the configured image model (for example change the background, remove objects, restyle). Saves the result in the project folder and shows it in the chat.",
            "parameters": {
                "type": "object",
                "properties": {
                    "image": {"type": "string", "description": "Source image path: a file in the project folder or an uploads/ path from the chat."},
                    "prompt": {"type": "string", "description": "What to change in the image."},
                    "path": {"type": "string", "description": "Output file path. Defaults to generated/edited-<time>.png."},
                    "size": {"type": "string", "description": "Output size such as 1024x1024."},
                    "model": {"type": "string", "description": "Image model name. Optional."},
                },
                "required": ["image", "prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_speech",
            "description": "Make a voice message from text (a spoken audio file). Uses the configured speech model, or local speech when the server has none. Saves it in the project folder and shows the audio player in the chat.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to speak."},
                    "path": {"type": "string", "description": "Output file path. Defaults to generated/speech-<time>.mp3."},
                    "voice": {"type": "string", "description": "Voice name such as alloy or nova."},
                    "model": {"type": "string", "description": "Speech model name. Optional."},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_video",
            "description": "Generate a short video from a text prompt with the configured video model. Waits for the result, saves an MP4 in the project folder and shows the player in the chat. Write the prompt in English for best results.",
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "description": "What happens in the video, in English. Describe subject, action, scene, camera and style."},
                    "path": {"type": "string", "description": "Output file path. Defaults to generated/video-<time>.mp4."},
                    "seconds": {"type": "integer", "description": "Video length in seconds (4 to 12, default 5)."},
                    "size": {"type": "string", "description": "Resolution: 720P, 1080P, 1K or 2K (optional)."},
                    "aspect_ratio": {"type": "string", "description": "Aspect ratio: 16:9, 9:16, 1:1, 4:3, 3:4 or 21:9 (optional, default 16:9)."},
                    "model": {"type": "string", "description": "Video model name. Optional."},
                },
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_pdf",
            "description": "Create a polished PDF from a structured specification. Workflow: write the content yourself, read the pdf skill with the skill tool, build the spec, call this tool, check the validation result, then tell the user the saved path (the PDF is also attached to the chat for download). The spec is a JSON object: title, author, language (auto, fa or en), page {size A4/Letter/Legal/A3/A5, orientation portrait/landscape, margin_mm 10-40}, theme {accent, heading_color, font_size 8-16}, footer, cover {title, subtitle, author, date, meta[]}, pages [{blocks: [...]}], or blocks [...] for one page. Block types: heading {level 1-4, text}; text {text}; bullets {items[]}; numbers {items[]}; table {header[] optional, rows[[...]], widths[] optional, caption}; image {path relative to the project folder, width, height, caption, align left/center/right}; quote {text}; code {text}; spacer {height}; page_break. For a simple document you can pass markdown instead of spec. The tool renders with ReportLab, validates the PDF with pypdf, and saves it in the project folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Output PDF path in the project folder, for example report.pdf."},
                    "spec": {"type": "object", "description": "Structured PDF specification (pages, blocks, tables, images)."},
                    "markdown": {"type": "string", "description": "Optional simple Markdown content used when spec is not given."},
                    "title": {"type": "string", "description": "Optional document title when the spec has none."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_document",
            "description": "Create a Word (.docx), PowerPoint (.pptx) or PDF (.pdf) file from Markdown text. Headings (#, ##), bullet lists (- ), numbered lists, tables and code blocks are kept. Persian text is written right-to-left. For slides, separate each slide with a line '---'; the first line of a slide is its title and '- ' lines are bullets. Saves the file in the project folder.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Output file path, for example report.docx, slides.pptx or report.pdf."},
                    "content": {"type": "string", "description": "Document text in Markdown. For slides, separate slides with a line '---'."},
                    "title": {"type": "string", "description": "Optional document title. For slides it is used only when content is empty."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_document",
            "description": "Read the text of a Word (.docx), PowerPoint (.pptx) or PDF (.pdf) file in the project folder. Word paragraphs come with their index numbers, slides with slide numbers, and PDF pages with page numbers and page size in points. Read before you edit so you use the right numbers and text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path in the project folder."},
                    "pages": {"type": "string", "description": "PDF pages to read, for example '1-3' or '2,5'. Default is the first 20 pages."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_document",
            "description": "Edit a Word (.docx), PowerPoint (.pptx) or PDF (.pdf) file in place. Actions for Word and slides: replace (old text to new text in the whole file; replace_all optional), append (Word only: add Markdown content at the end), set_paragraph (Word: index, text), delete_paragraph (Word: index). Actions for slides: add_slide (title, bullets; optional index to insert after that slide), delete_slide (index), set_slide_title (index, title). Actions for PDF: add_text (text, page, x, y in points from the top-left corner, optional size and cover=true paints a white box over the old text first), delete_pages (pages), rotate (pages, degrees), merge (file: append another PDF), extract (pages, output: save pages to a new PDF). To rewrite a PDF completely, read it, change the text and build a new PDF with create_document.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File to edit in the project folder."},
                    "action": {"type": "string", "description": "replace, append, set_paragraph, delete_paragraph, add_slide, delete_slide, set_slide_title, add_text, delete_pages, rotate, merge or extract."},
                    "old": {"type": "string", "description": "Text to find for replace."},
                    "new": {"type": "string", "description": "Replacement text for replace."},
                    "replace_all": {"type": "boolean", "description": "Replace every match instead of the first one."},
                    "content": {"type": "string", "description": "Markdown content for append, or slide body for add_slide."},
                    "index": {"type": "integer", "description": "Paragraph index or slide index."},
                    "title": {"type": "string", "description": "Title for add_slide or set_slide_title."},
                    "bullets": {"type": "array", "items": {"type": "string"}, "description": "Bullet lines for add_slide."},
                    "text": {"type": "string", "description": "New paragraph text or PDF overlay text."},
                    "page": {"type": "integer", "description": "PDF page number for add_text (starts at 1)."},
                    "pages": {"type": "string", "description": "PDF page numbers, for example '1' or '2-4' or '1,3'."},
                    "x": {"type": "number", "description": "PDF text x position in points from the left edge (default 40)."},
                    "y": {"type": "number", "description": "PDF text y position in points from the top edge (default 40)."},
                    "size": {"type": "number", "description": "PDF text size in points (default 12)."},
                    "cover": {"type": "boolean", "description": "PDF: paint a white box behind the new text to hide old text."},
                    "degrees": {"type": "integer", "description": "Rotation for rotate: 90, 180 or 270."},
                    "file": {"type": "string", "description": "Second PDF path for merge."},
                    "output": {"type": "string", "description": "Output PDF path for extract."},
                },
                "required": ["path", "action"],
            },
        },
    },
]

DANGEROUS_PATTERNS = [
    (r"\brm\s+(?:-[a-zA-Z]*\s+)*-[a-zA-Z]*(?:[rR][a-zA-Z]*f|f[a-zA-Z]*[rR])[a-zA-Z]*\b", "recursive or forced delete"),
    (r"\brm\b[^;&|]*\s--(?:recursive|force)\b", "recursive or forced delete"),
    (r"\brm\s+(?:-[a-zA-Z]*\s+)*-[a-zA-Z]*[rR][a-zA-Z]*\b", "recursive delete"),
    (r"\bsudo\b|\bdoas\b|(?:^|[;&|]\s*)su(?:\s|$)", "administrator or user switch"),
    (r"\bgit\s+reset\s+--hard\b|\bgit\s+clean\s+-[a-zA-Z]*f", "discard uncommitted work"),
    (r"\bgit\s+push\b[^;&|]*\s(?:--force\b|-f\b|--force-with-lease\b)", "force push"),
    (r"\bdd\s+if=|\bmkfs(?:\.\w+)?\b|\bfdisk\b|\bparted\b", "disk write or format"),
    (r"\b(?:shutdown|reboot|poweroff|halt)\b", "shut down the machine"),
    (r"\b(?:chmod|chown)\s+[^;&|]*(?:-R\b|--recursive\b)", "recursive permission change"),
    (r"\b(?:curl|wget)\b[^;&|]*\|\s*(?:ba|z)?sh\b", "run a remote script"),
    (r"\bkill\s+-9\b|\bkillall\b|\bpkill\b", "force kill processes"),
    (r"\b(?:crontab\s+-r|useradd|userdel|passwd)\b", "change system accounts or scheduled jobs"),
    (r">\s*/dev/(?:sd|nvme|mmcblk)|>\s*/etc/", "overwrite a system file"),
    (r"(?i)\b(?:rd|rmdir|del|erase)\b[^;&|]*/[a-zA-Z]*[sqf]\b", "recursive or forced delete"),
    (r"(?i)\bformat\s+[a-zA-Z]:", "disk write or format"),
    (r"(?i)\b(?:Remove-Item|ri|rm)\b[^;&|]*-(?:Recurse|Force|r|fo)\b", "recursive or forced delete"),
    (r"(?i)\b(?:Stop-Computer|Restart-Computer)\b", "shut down the machine"),
]


def dangerous_reason(command):
    text = str(command or "")
    for pattern, reason in DANGEROUS_PATTERNS:
        if re.search(pattern, text):
            return reason
    return None


def truncate(text, limit=None):
    limit = limit or config.MAX_RESULT_CHARS
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n... [truncated {len(text) - limit} characters]"


def workspace_root(workspace):
    root = Path(workspace).expanduser()
    if not root.is_dir():
        raise ToolError(f"workspace directory does not exist: {root}")
    return root.resolve()


def resolve_path(root, path):
    raw = (path or "").strip()
    candidate = Path(raw).expanduser() if raw else root
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    if resolved != root and root not in resolved.parents:
        raise ToolError(f"path is outside workspace: {path}")
    return resolved


def to_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def shell_command(command):
    if not isinstance(command, str):
        raise ToolError("command must be a string")
    if os.name == "nt":
        for name in ("pwsh", "powershell"):
            path = shutil.which(name)
            if path:
                return [path, "-NoProfile", "-Command", command]
        return [os.environ.get("COMSPEC") or "cmd.exe", "/c", command]
    return ["bash", "-lc", command]


def tool_run_command(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    command = str(args.get("command") or "").strip()
    if not command:
        raise ToolError("command is required")
    timeout = max(1, min(to_int(args.get("timeout"), 60), config.TOOL_TIMEOUT))
    hooks = {}
    if isinstance(session, dict):
        hooks = session.get("hooks") or {}
    is_cancelled = hooks.get("is_cancelled") if callable(hooks.get("is_cancelled")) else (lambda: False)
    proc = subprocess.Popen(
        shell_command(command),
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        start_new_session=(os.name != "nt"),
        creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0),
    )

    def kill_tree():
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                try:
                    proc.terminate()
                except (ProcessLookupError, OSError):
                    pass
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    try:
                        proc.kill()
                    except (ProcessLookupError, OSError):
                        pass
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
    start = time.time()
    cancelled = False
    timed_out = False
    while proc.poll() is None:
        if is_cancelled():
            cancelled = True
            break
        if time.time() - start >= timeout:
            timed_out = True
            break
        time.sleep(0.2)
    if cancelled:
        kill_tree()
        stdout = ""
        stderr = ""
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            pass
        partial = stdout if isinstance(stdout, str) else ""
        raise ToolError(f"command cancelled by user\n{partial[:2000]}")
    if timed_out:
        kill_tree()
        stdout = ""
        try:
            stdout, _ = proc.communicate(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            pass
        partial = stdout if isinstance(stdout, str) else ""
        raise ToolError(f"command timed out after {timeout}s\n{partial[:2000]}")
    stdout, stderr = proc.communicate()
    parts = []
    if stdout and stdout.strip():
        parts.append(stdout.rstrip())
    if stderr and stderr.strip():
        parts.append("[stderr]\n" + stderr.rstrip())
    parts.append(f"[exit code {proc.returncode}]")
    return "\n".join(parts)


def tool_read_file(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    path = resolve_path(root, args.get("path"))
    if not path.exists():
        raise ToolError(f"file not found: {args.get('path')}")
    if path.is_dir():
        raise ToolError(f"is a directory: {args.get('path')}")
    if path.suffix.lower() in IMAGE_TYPES:
        raise ToolError("this is an image; use view_image to look at it")
    size = path.stat().st_size
    if size > MAX_READ_BYTES:
        raise ToolError(f"file is too large ({size} bytes)")
    data = path.read_bytes()
    if b"\x00" in data[:4096]:
        if path.suffix.lower() in IMAGE_TYPES:
            raise ToolError("this is an image; use view_image to look at it")
        raise ToolError("cannot read a binary file")
    lines = data.decode("utf-8", "replace").splitlines()
    start = max(1, to_int(args.get("start_line"), 1))
    end = min(len(lines), max(start, to_int(args.get("end_line"), start + 399)))
    selected = lines[start - 1 : end]
    numbered = "\n".join(f"{number:>5}  {line}" for number, line in enumerate(selected, start=start))
    if end < len(lines):
        numbered += f"\n[{start}-{end} of {len(lines)} lines]"
    return numbered or "[empty file]"


def make_diff(root, path, before, after, limit=6000):
    if before == after:
        return ""
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        rel = str(path)
    lines = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=f"a/{rel}",
        tofile=f"b/{rel}",
        lineterm="",
    )
    text = "\n".join(lines)
    if len(text) > limit:
        text = text[:limit].rstrip() + "\n... [diff truncated]"
    return text


FORMATTERS = {
    ".py": [("black", []), ("ruff", ["format"])],
    ".js": [("prettier", ["--write"])],
    ".jsx": [("prettier", ["--write"])],
    ".ts": [("prettier", ["--write"])],
    ".tsx": [("prettier", ["--write"])],
    ".json": [("prettier", ["--write"])],
    ".css": [("prettier", ["--write"])],
    ".scss": [("prettier", ["--write"])],
    ".html": [("prettier", ["--write"])],
    ".md": [("prettier", ["--write"])],
    ".go": [("gofmt", ["-w"])],
    ".rs": [("rustfmt", [])],
}

PROJECT_FORMAT_CONFIGS = {
    ".py": ["pyproject.toml", "setup.cfg", "ruff.toml", ".ruff.toml"],
    ".js": [".prettierrc", ".prettierrc.json", ".prettierrc.js", "prettier.config.js"],
    ".ts": [".prettierrc", ".prettierrc.json", ".prettierrc.js", "prettier.config.js"],
    ".rs": ["rustfmt.toml", ".rustfmt.toml"],
    ".go": ["go.mod"],
}


def find_formatter(root, name):
    if os.name == "nt":
        candidates = [
            root / "node_modules" / ".bin" / (name + ".cmd"),
            root / "node_modules" / ".bin" / (name + ".exe"),
            root / ".venv" / "Scripts" / (name + ".exe"),
            root / ".venv" / "Scripts" / (name + ".cmd"),
            root / "venv" / "Scripts" / (name + ".exe"),
            root / "venv" / "Scripts" / (name + ".cmd"),
        ]
    else:
        candidates = [
            root / "node_modules" / ".bin" / name,
            root / ".venv" / "bin" / name,
            root / "venv" / "bin" / name,
        ]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def project_has_formatter_config(root, suffix):
    names = list(PROJECT_FORMAT_CONFIGS.get(suffix, []))
    if suffix in (".js", ".jsx", ".ts", ".tsx", ".json", ".css", ".scss", ".html", ".md"):
        package = root / "package.json"
        if package.is_file():
            try:
                if '"prettier"' in package.read_text(encoding="utf-8", errors="replace"):
                    return True
            except OSError:
                pass
    if suffix == ".py":
        pyproject = root / "pyproject.toml"
        if pyproject.is_file():
            try:
                text = pyproject.read_text(encoding="utf-8", errors="replace")
                if "[tool.black]" in text or "[tool.ruff" in text:
                    return True
            except OSError:
                pass
    return any((root / name).is_file() for name in names)


def format_file(root, path):
    mode = str(config.AUTO_FORMAT or "auto").strip().lower()
    if mode in ("0", "false", "no", "off"):
        return ""
    commands = FORMATTERS.get(path.suffix.lower())
    if not commands:
        return ""
    suffix = path.suffix.lower()
    use_global = mode in ("1", "true", "yes", "on") or project_has_formatter_config(root, suffix)
    for name, base_args in commands:
        executable = find_formatter(root, name)
        if executable is None and use_global:
            executable = shutil.which(name)
            if executable is None and name == "black":
                local_black = Path.home() / ".local" / "bin" / "black"
                if local_black.is_file() and os.access(local_black, os.X_OK):
                    executable = str(local_black)
        if executable is None:
            continue
        argv = [executable, *base_args, str(path)]
        if os.name == "nt" and executable.lower().endswith((".cmd", ".bat")):
            argv = [os.environ.get("COMSPEC") or "cmd.exe", "/c", *argv]
        try:
            proc = subprocess.run(
                argv,
                cwd=str(root),
                capture_output=True,
                text=True,
                errors="replace",
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode == 0:
            return name
    return ""


def finish_file_write(root, path, content):
    path.write_text(content, encoding="utf-8")
    formatted_with = format_file(root, path)
    after = content
    if formatted_with:
        try:
            after = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            after = content
    return after, formatted_with


def tool_write_file(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    path = resolve_path(root, args.get("path"))
    if path == root:
        raise ToolError("path must point to a file")
    content = args.get("content")
    if not isinstance(content, str):
        content = ""
    before = ""
    if path.is_file():
        try:
            before = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            before = ""
    path.parent.mkdir(parents=True, exist_ok=True)
    after, formatted_with = finish_file_write(root, path, content)
    diff = make_diff(root, path, before, after)
    text = f"wrote {len(after)} characters to {path.relative_to(root)}"
    if formatted_with:
        text += f" (formatted with {formatted_with})"
    return {"text": text, "diff": diff}


def tool_edit_file(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    path = resolve_path(root, args.get("path"))
    if not path.is_file():
        raise ToolError(f"file not found: {args.get('path')}")
    raw_edits = args.get("edits")
    if isinstance(raw_edits, list) and raw_edits:
        edits = [item for item in raw_edits if isinstance(item, dict)]
    else:
        edits = [args]
    if not edits:
        raise ToolError("old_text is required")
    content = path.read_text(encoding="utf-8", errors="replace")
    original = content
    applied = 0
    for index, edit in enumerate(edits, start=1):
        old_text = edit.get("old_text")
        new_text = edit.get("new_text")
        if not isinstance(old_text, str) or old_text == "":
            raise ToolError(f"edit {index}: old_text is required")
        if not isinstance(new_text, str):
            new_text = ""
        count = content.count(old_text)
        if count == 0:
            raise ToolError(f"edit {index}: old_text was not found in the file")
        if edit.get("replace_all"):
            content = content.replace(old_text, new_text)
            applied += count
        else:
            if count > 1:
                raise ToolError(f"edit {index}: old_text matched {count} times; give a unique match")
            content = content.replace(old_text, new_text, 1)
            applied += 1
    path.write_text(content, encoding="utf-8")
    formatted_with = format_file(root, path)
    after = content
    if formatted_with:
        try:
            after = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            after = content
    diff = make_diff(root, path, original, after)
    text = f"edited {path.relative_to(root)} ({applied} change{'s' if applied != 1 else ''})"
    if formatted_with:
        text += f" (formatted with {formatted_with})"
    return {"text": text, "diff": diff}


def tool_list_directory(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    path = resolve_path(root, args.get("path"))
    if not path.is_dir():
        raise ToolError(f"directory not found: {args.get('path') or '.'}")
    entries = sorted(path.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
    lines = []
    for entry in entries[:300]:
        if entry.is_dir():
            lines.append(f"dir  {entry.name}/")
        else:
            try:
                size = entry.stat().st_size
            except OSError:
                size = 0
            lines.append(f"file {entry.name} ({size} bytes)")
    if len(entries) > 300:
        lines.append(f"... [{len(entries) - 300} more entries]")
    return "\n".join(lines) or "[empty directory]"


def iter_files(start, pattern):
    for current, dirs, files in os.walk(start):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            if pattern and not fnmatch.fnmatch(name, pattern):
                continue
            yield Path(current) / name


def tool_find_files(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    pattern = str(args.get("pattern") or "").strip()
    if not pattern:
        raise ToolError("pattern is required")
    base = resolve_path(root, args.get("path"))
    if not base.exists():
        raise ToolError(f"path not found: {args.get('path')}")
    limit = max(1, min(to_int(args.get("max_results"), 100), 500))
    targets = [base] if base.is_file() else iter_files(base, None)
    use_path = "/" in pattern
    matches = []
    for file_path in targets:
        if use_path:
            rel = file_path.relative_to(base).as_posix()
            if not (fnmatch.fnmatch(rel, pattern) or (pattern.startswith("**/") and fnmatch.fnmatch(rel, pattern[3:]))):
                continue
        elif not fnmatch.fnmatch(file_path.name, pattern):
            continue
        matches.append(str(file_path.relative_to(root)))
        if len(matches) >= limit:
            matches.append("... [more matches hidden]")
            break
    return "\n".join(matches) or "[no matches]"


def tool_search_files(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    pattern = str(args.get("pattern") or "")
    if not pattern:
        raise ToolError("pattern is required")
    try:
        regex = re.compile(pattern)
    except re.error as exc:
        raise ToolError(f"invalid regular expression: {exc}")
    base = resolve_path(root, args.get("path"))
    if not base.exists():
        raise ToolError(f"path not found: {args.get('path')}")
    name_filter = str(args.get("glob") or "").strip() or None
    if base.is_file():
        targets = [base] if not name_filter or fnmatch.fnmatch(base.name, name_filter) else []
    else:
        targets = iter_files(base, name_filter)
    matches = []
    for file_path in targets:
        try:
            if file_path.stat().st_size > MAX_SEARCH_BYTES:
                continue
            raw = file_path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw[:4096]:
            continue
        text = raw.decode("utf-8", "replace")
        for number, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                matches.append(f"{file_path.relative_to(root)}:{number}: {line.strip()[:240]}")
                if len(matches) >= 100:
                    return "\n".join(matches) + "\n... [more matches hidden]"
    return "\n".join(matches) or "[no matches]"


class TextExtractor(HTMLParser):
    BLOCK_TAGS = {"p", "br", "div", "li", "tr", "pre", "section", "article", "table", "ul", "ol"}
    SKIP_TAGS = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP_TAGS:
            self.skip += 1
        elif tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP_TAGS and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def tool_fetch_url(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    url = str(args.get("url") or "").strip()
    if not url:
        raise ToolError("url is required")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) TozAgent/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            content_type = response.headers.get("Content-Type", "")
            raw = response.read(MAX_FETCH_BYTES)
    except urllib.error.HTTPError as exc:
        raise ToolError(f"HTTP {exc.code} for {url}")
    except urllib.error.URLError as exc:
        raise ToolError(str(exc.reason))
    except TimeoutError:
        raise ToolError("request timed out")
    text = raw.decode("utf-8", "replace")
    if "html" in content_type.lower() or "<html" in text[:500].lower():
        extractor = TextExtractor()
        extractor.feed(text)
        text = extractor.text()
    return text.strip() or "[empty page]"


def clean_html_text(value):
    text = re.sub(r"<[^>]+>", " ", value or "")
    return " ".join(html.unescape(text).split())


def decode_bing_url(url):
    parsed = urllib.parse.urlparse(url)
    if "bing.com" not in parsed.netloc or not parsed.path.startswith("/ck/a"):
        return url
    query = urllib.parse.parse_qs(parsed.query)
    raw = (query.get("u") or [""])[0]
    if raw.startswith("a1"):
        raw = raw[2:]
    try:
        decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode(
            "utf-8", "replace"
        )
    except Exception:
        return url
    return decoded if decoded.startswith("http") else url


def parse_bing_results(body, limit):
    blocks = re.findall(r'<li class="b_algo".*?</li>', body, re.S)
    results = []
    for block in blocks:
        match = re.search(
            r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S
        )
        if match is None:
            continue
        title = clean_html_text(match.group(2))
        url = decode_bing_url(html.unescape(match.group(1)))
        if not title or not url.startswith("http"):
            continue
        paragraph = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        snippet = clean_html_text(paragraph.group(1)) if paragraph else ""
        if not snippet:
            snippet = clean_html_text(
                re.sub(r"<h2[^>]*>.*?</h2>", " ", block, flags=re.S)
            )[:220]
        results.append(
            {"title": title[:160], "url": url, "snippet": snippet[:300]}
        )
        if len(results) >= limit:
            break
    return results


def tool_web_search(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    query = str(args.get("query") or "").strip()
    if not query:
        raise ToolError("query is required")
    limit = max(1, min(to_int(args.get("max_results"), 5), 10))
    url = "https://www.bing.com/search?" + urllib.parse.urlencode(
        {"q": query, "setlang": "en"}
    )
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read(MAX_FETCH_BYTES).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise ToolError(f"search failed: HTTP {exc.code}")
    except urllib.error.URLError as exc:
        raise ToolError(f"search failed: {exc.reason}")
    except TimeoutError:
        raise ToolError("search timed out")
    results = parse_bing_results(body, limit)
    if not results:
        raise ToolError("search returned no results; the search page may be blocked")
    lines = []
    for index, item in enumerate(results, start=1):
        lines.append(f"{index}. {item['title']}\n   {item['url']}")
        if item["snippet"]:
            lines.append(f"   {item['snippet']}")
    return "\n".join(lines)


def tool_view_image(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    raw = str(args.get("path") or "").strip()
    if raw.startswith("uploads/"):
        base = Path(config.UPLOAD_DIR).resolve()
        path = (base / raw[len("uploads/") :]).resolve()
        if base not in path.parents:
            raise ToolError(f"image not found: {raw}")
    else:
        path = resolve_path(root, raw)
    if not path.is_file():
        raise ToolError(f"image not found: {args.get('path')}")
    mime = IMAGE_TYPES.get(path.suffix.lower())
    if mime is None:
        raise ToolError("supported image types: png, jpg, jpeg, gif, webp")
    size = path.stat().st_size
    if size > config.MAX_IMAGE_BYTES:
        raise ToolError(
            f"image is too large ({size} bytes, max {config.MAX_IMAGE_BYTES} bytes)"
        )
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    label = raw if raw.startswith("uploads/") else str(path.relative_to(root))
    return {
        "text": f"Image {label} ({size} bytes) is attached below. Look at it and use what you see.",
        "attachments": [{"mime": mime, "data": encoded}],
    }


def format_todos(items):
    if not items:
        return "[todo list is empty]"
    marks = {"pending": "[ ]", "in_progress": "[~]", "done": "[x]"}
    return "\n".join(
        f"{marks.get(item.get('status'), '[ ]')} {item.get('text', '')}" for item in items
    )


def tool_todo(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    hooks = (session or {}).get("hooks") or {}
    load = hooks.get("load_todos")
    save = hooks.get("save_todos")
    if load is None or save is None:
        raise ToolError("todo list is not available")
    action = str(args.get("action") or "list").strip().lower()
    if action == "list":
        return format_todos(load())
    if action != "set":
        raise ToolError("action must be set or list")
    raw = args.get("todos")
    if not isinstance(raw, list):
        raise ToolError("todos must be a list")
    items = []
    for entry in raw[:50]:
        if isinstance(entry, dict):
            text = str(entry.get("text") or entry.get("content") or "").strip()[:300]
            status = str(entry.get("status") or "pending").strip().lower()
        else:
            text = str(entry).strip()[:300]
            status = "pending"
        if not text:
            continue
        if status not in ("pending", "in_progress", "done"):
            status = "pending"
        items.append({"text": text, "status": status})
    save(items)
    return format_todos(items)


def tool_clarify(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    hooks = (session or {}).get("hooks") or {}
    ask = hooks.get("ask")
    if ask is None:
        raise ToolError("asking the user is not available")
    question = str(args.get("question") or "").strip()
    if not question:
        raise ToolError("question is required")
    raw_options = args.get("options")
    options = []
    if isinstance(raw_options, list):
        options = [str(item).strip()[:200] for item in raw_options if str(item).strip()][:6]
    answer = ask(question, options)
    return f"The user answered: {answer}"


def tool_memory(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    try:
        return memory.manage_memory(
            args.get("target"), args.get("action"), args.get("content") or "", args.get("old_text") or ""
        )
    except ValueError as exc:
        raise ToolError(str(exc))


def tool_lesson(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    action = str(args.get("action") or "list").strip().lower()
    try:
        if action in ("save", "add", "update"):
            return experience.save_lesson(args.get("name"), args.get("content") or "")
        if action == "remove":
            return experience.remove_lesson(args.get("name") or "")
        if action == "search":
            items = experience.search_lessons(args.get("query") or "")
            if not items:
                return "no matching lessons"
            return "\n\n".join(f"## {item['name']}\n{item['content']}" for item in items)
        if action == "list":
            names = experience.lesson_titles()
            return "\n".join(f"- {name}" for name in names) if names else "no lessons saved yet"
        raise ValueError("action must be save, remove, search or list")
    except ValueError as exc:
        raise ToolError(str(exc))


def tool_recall(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    try:
        return memory.recall(args.get("query") or "")
    except ValueError as exc:
        raise ToolError(str(exc))


def tool_skill(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    paths = [Path(config.BASE_DIR) / "SKILL.md"]
    local = root / "SKILL.md"
    if local.is_file() and local.resolve() not in [p.resolve() for p in paths if p.is_file()]:
        paths.append(local)
    chunks = []
    for path in paths:
        if path.is_file():
            chunks.append(path.read_text(encoding="utf-8", errors="replace"))
    name = str(args.get("name") or "").strip().lower()
    if not chunks and not experience.list_lessons():
        raise ToolError("SKILL.md was not found")
    content = "\n\n".join(chunks)
    if not name:
        learned = experience.snapshot()
        if learned:
            content = (content + "\n\n# Learned lessons\n\n" + learned).strip()
        return content
    lines = content.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.startswith("## ") and name in line[3:].strip().lower():
            start = index
            break
    if start is not None:
        end = len(lines)
        for index in range(start + 1, len(lines)):
            if lines[index].startswith("## "):
                end = index
                break
        return "\n".join(lines[start:end]).strip()
    for item in experience.list_lessons():
        if name in item["name"].lower() or item["name"].lower() in name:
            return f"## {item['name']}\n{item['content']}"
    raise ToolError(f"skill not found: {name}")


def tool_browser(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    runner = Path(config.BASE_DIR) / "browser_runner.js"
    if not runner.is_file():
        raise ToolError("browser runner is missing")
    payload = {
        "url": str(args.get("url") or "").strip(),
        "steps": args.get("steps") if isinstance(args.get("steps"), list) else [],
        "timeout": max(5, min(to_int(args.get("timeout"), 60), 180)),
    }
    if not payload["url"] and not payload["steps"]:
        raise ToolError("url or steps is required")
    screenshot = None
    if args.get("screenshot"):
        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            raw_path = f"generated/browser-{time.strftime('%Y%m%d-%H%M%S')}.png"
        target = resolve_path(root, raw_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload["screenshot"] = str(target)
        screenshot = target
    try:
        proc = subprocess.run(
            ["node", str(runner), json.dumps(payload)],
            cwd=str(root),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=payload["timeout"] + 40,
        )
    except FileNotFoundError:
        raise ToolError("node is not installed; the browser tool needs node and playwright")
    except subprocess.TimeoutExpired:
        raise ToolError("browser timed out")
    if proc.returncode != 0:
        raise ToolError((proc.stderr or "browser failed").strip()[:500])
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        raise ToolError("browser returned invalid output")
    lines = [f"URL: {data.get('url') or payload['url']}", f"Title: {data.get('title') or ''}"]
    if data.get("results"):
        lines.append("\n".join(str(item) for item in data["results"]))
    text = str(data.get("text") or "").strip()
    lines.append(text or "[page has no text]")
    if screenshot is not None:
        lines.append(f"\nScreenshot saved to {screenshot.relative_to(root)}")
    return "\n".join(lines)


def media_settings(session):
    return (session or {}).get("settings") or {}


def generated_path(root, args, default_name):
    raw = str(args.get("path") or "").strip()
    target = resolve_path(root, raw or default_name)
    if target == root or target.is_dir():
        raise ToolError("path must point to a file")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def save_media_item(session, target, kind):
    hooks = (session or {}).get("hooks") or {}
    save_media = hooks.get("save_media")
    if save_media is None:
        return []
    try:
        item = save_media(str(target), kind)
    except Exception:
        return []
    return [item] if item else []


def saved_result(root, target, data, kind, session):
    rel = str(target.relative_to(root))
    return {
        "text": f"saved {kind} to {rel} ({len(data)} bytes). The {'media' if kind != 'image' else 'image'} is shown in the chat.",
        "media": save_media_item(session, target, kind),
    }


def resolve_image_input(root, raw):
    raw = str(raw or "").strip()
    if not raw:
        raise ToolError("image path is required")
    if raw.startswith("uploads/"):
        base = Path(config.UPLOAD_DIR).resolve()
        path = (base / raw[len("uploads/") :]).resolve()
        if base not in path.parents:
            raise ToolError(f"image not found: {raw}")
    else:
        path = resolve_path(root, raw)
    if not path.is_file():
        raise ToolError(f"image not found: {raw}")
    mime = IMAGE_TYPES.get(path.suffix.lower())
    if mime is None:
        raise ToolError("supported image types: png, jpg, jpeg, gif, webp")
    if path.stat().st_size > config.MAX_IMAGE_BYTES:
        raise ToolError("image is too large")
    return path, mime


def tool_generate_image(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ToolError("prompt is required")
    target = generated_path(
        root, args, f"generated/image-{time.strftime('%Y%m%d-%H%M%S')}.png"
    )
    try:
        data = media.generate_image(
            media_settings(session), prompt, size=str(args.get("size") or ""), model=str(args.get("model") or "")
        )
    except media.MediaError as exc:
        raise ToolError(str(exc))
    if data.lstrip()[:4].lower() == b"<svg" or b"<svg" in data[:500].lower():
        if target.suffix.lower() != ".svg":
            target = target.with_name(target.stem + ".svg")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return saved_result(root, target, data, "image", session)


def tool_edit_image(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ToolError("prompt is required")
    source, mime = resolve_image_input(root, args.get("image"))
    target = generated_path(
        root, args, f"generated/edited-{time.strftime('%Y%m%d-%H%M%S')}.png"
    )
    try:
        data = media.edit_image(
            media_settings(session),
            prompt,
            source.read_bytes(),
            source.name,
            mime,
            size=str(args.get("size") or ""),
            model=str(args.get("model") or ""),
        )
    except media.MediaError as exc:
        raise ToolError(str(exc))
    if data.lstrip()[:4].lower() == b"<svg" or b"<svg" in data[:500].lower():
        if target.suffix.lower() != ".svg":
            target = target.with_name(target.stem + ".svg")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return saved_result(root, target, data, "image", session)


def tool_generate_speech(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    text = str(args.get("text") or "").strip()
    if not text:
        raise ToolError("text is required")
    target = generated_path(
        root, args, f"generated/speech-{time.strftime('%Y%m%d-%H%M%S')}.mp3"
    )
    try:
        data, ext = media.generate_speech(
            media_settings(session), text, voice=str(args.get("voice") or ""), model=str(args.get("model") or "")
        )
    except media.MediaError as exc:
        raise ToolError(str(exc))
    if ext != target.suffix.lower().lstrip("."):
        target = target.with_suffix("." + ext)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return saved_result(root, target, data, "audio", session)


def tool_generate_video(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ToolError("prompt is required")
    seconds = max(1, min(to_int(args.get("seconds"), 5), 60))
    target = generated_path(
        root, args, f"generated/video-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
    )
    try:
        data = media.generate_video(
            media_settings(session),
            prompt,
            seconds=seconds,
            size=str(args.get("size") or ""),
            model=str(args.get("model") or ""),
            aspect_ratio=str(args.get("aspect_ratio") or ""),
        )
    except media.MediaError as exc:
        raise ToolError(str(exc))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return saved_result(root, target, data, "video", session)


def tool_create_pdf(root: Path, args: dict[str, Any], session: Optional[dict[str, Any]] = None) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    target = resolve_path(root, args.get("path"))
    if target == root or target.is_dir():
        raise ToolError("path must point to a file")
    raw_spec = args.get("spec")
    markdown = args.get("markdown") if isinstance(args.get("markdown"), str) else ""
    if not markdown and isinstance(args.get("content"), str):
        markdown = args.get("content")
    title = str(args.get("title") or "").strip()
    try:
        from . import pdf_builder

        report = pdf_builder.build_pdf(
            target, raw_spec=raw_spec, markdown=markdown, title=title, root=root
        )
    except documents.DocumentError as exc:
        raise ToolError(str(exc))
    media = save_media_item(session, target, "file")
    lines = [
        f"created PDF file {target.name}",
        f"Saved at {target.relative_to(root)}.",
        f"Pages: {report['pages']} ({report['bytes']} bytes, {report['text_chars']} text characters).",
        "Validation: passed (file exists, PDF header is valid, pages open, text is readable).",
    ]
    for warning in report["warnings"]:
        lines.append(f"Warning: {warning}.")
    if media:
        lines.append("Delivery: the PDF is attached to this reply as a download link in the chat.")
    else:
        lines.append("Delivery: the PDF is saved in the project folder.")
    return {"text": "\n".join(lines), "media": media}


def tool_create_document(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    target = resolve_path(root, args.get("path"))
    if target == root or target.is_dir():
        raise ToolError("path must point to a file")
    content = args.get("content") if isinstance(args.get("content"), str) else ""
    title = str(args.get("title") or "").strip()
    try:
        summary = documents.create_document(target, content, title)
    except documents.DocumentError as exc:
        raise ToolError(str(exc))
    return f"{summary} ({target.stat().st_size} bytes). Saved at {target.relative_to(root)}."


def tool_read_document(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    target = resolve_path(root, args.get("path"))
    pages = str(args.get("pages") or "").strip()
    try:
        return documents.read_document(target, pages)
    except documents.DocumentError as exc:
        raise ToolError(str(exc))


def tool_edit_document(root: Path, args: dict[str, Any]) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    target = resolve_path(root, args.get("path"))
    if target == root or not target.is_file():
        raise ToolError(f"file not found: {args.get('path')}")
    payload = dict(args)
    if str(args.get("file") or "").strip():
        payload["file_path"] = resolve_path(root, args.get("file"))
    if str(args.get("output") or "").strip():
        output = resolve_path(root, args.get("output"))
        if output == root or output.is_dir():
            raise ToolError("output must point to a file")
        payload["output_path"] = output
    try:
        summary = documents.edit_document(target, payload)
    except documents.DocumentError as exc:
        raise ToolError(str(exc))
    return f"{summary} ({target.relative_to(root)})."


HANDLERS = {
    "run_command": tool_run_command,
    "read_file": tool_read_file,
    "write_file": tool_write_file,
    "edit_file": tool_edit_file,
    "list_directory": tool_list_directory,
    "find_files": tool_find_files,
    "search_files": tool_search_files,
    "fetch_url": tool_fetch_url,
    "web_search": tool_web_search,
    "view_image": tool_view_image,
    "create_pdf": tool_create_pdf,
    "create_document": tool_create_document,
    "read_document": tool_read_document,
    "edit_document": tool_edit_document,
}

SESSION_HANDLERS = {
    "todo": tool_todo,
    "clarify": tool_clarify,
    "memory": tool_memory,
    "lesson": tool_lesson,
    "recall": tool_recall,
    "skill": tool_skill,
    "browser": tool_browser,
    "generate_image": tool_generate_image,
    "edit_image": tool_edit_image,
    "generate_speech": tool_generate_speech,
    "generate_video": tool_generate_video,
}


def _takes_session(handler):
    try:
        return "session" in inspect.signature(handler).parameters
    except (TypeError, ValueError):
        return True


def execute_tool(
    root: Path, name: str, arguments: dict[str, Any], session: Optional[dict[str, Any]] = None
) -> tuple[bool, str, List[dict[str, Any]], str, List[dict[str, Any]]]:
    args = arguments if isinstance(arguments, dict) else {}
    handler = HANDLERS.get(name)
    session_handler = SESSION_HANDLERS.get(name)
    if handler is None and session_handler is None:
        return False, f"error: unknown tool {name}", [], "", []
    try:
        if handler is not None:
            if _takes_session(handler):
                result = handler(root, args, session)
            else:
                result = handler(root, args)
        else:
            result = session_handler(root, args, session)
        if isinstance(result, dict):
            text = truncate(str(result.get("text") or ""))
            attachments = result.get("attachments") or []
            diff = str(result.get("diff") or "")
            media = result.get("media") or []
            return True, text, attachments, diff, media
        return True, truncate(str(result)), [], "", []
    except ToolError as exc:
        return False, f"error: {exc}", [], "", []
    except Exception as exc:
        return False, f"error: {type(exc).__name__}: {exc}", [], "", []
