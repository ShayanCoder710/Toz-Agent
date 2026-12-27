import base64
import fnmatch
import os
import re
import subprocess
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

import config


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
            "description": "Run a bash command in the project folder. Returns stdout, stderr and exit code.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Bash command."},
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
]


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


def tool_run_command(root, args):
    command = str(args.get("command") or "").strip()
    if not command:
        raise ToolError("command is required")
    timeout = max(1, min(to_int(args.get("timeout"), 60), config.TOOL_TIMEOUT))
    try:
        proc = subprocess.run(
            ["bash", "-lc", command],
            cwd=str(root),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout if isinstance(exc.stdout, str) else ""
        raise ToolError(f"command timed out after {timeout}s\n{partial[:2000]}")
    parts = []
    if proc.stdout and proc.stdout.strip():
        parts.append(proc.stdout.rstrip())
    if proc.stderr and proc.stderr.strip():
        parts.append("[stderr]\n" + proc.stderr.rstrip())
    parts.append(f"[exit code {proc.returncode}]")
    return "\n".join(parts)


def tool_read_file(root, args):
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


def tool_write_file(root, args):
    path = resolve_path(root, args.get("path"))
    if path == root:
        raise ToolError("path must point to a file")
    content = args.get("content")
    if not isinstance(content, str):
        content = ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"wrote {len(content)} characters to {path.relative_to(root)}"


def tool_edit_file(root, args):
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
    return f"edited {path.relative_to(root)} ({applied} change{'s' if applied != 1 else ''})"


def tool_list_directory(root, args):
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


def tool_find_files(root, args):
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


def tool_search_files(root, args):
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


def tool_fetch_url(root, args):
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


def tool_view_image(root, args):
    path = resolve_path(root, args.get("path"))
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
    return {
        "text": f"Image {path.relative_to(root)} ({size} bytes) is attached below. Look at it and use what you see.",
        "attachments": [{"mime": mime, "data": encoded}],
    }


HANDLERS = {
    "run_command": tool_run_command,
    "read_file": tool_read_file,
    "write_file": tool_write_file,
    "edit_file": tool_edit_file,
    "list_directory": tool_list_directory,
    "find_files": tool_find_files,
    "search_files": tool_search_files,
    "fetch_url": tool_fetch_url,
    "view_image": tool_view_image,
}


def execute_tool(root, name, arguments):
    handler = HANDLERS.get(name)
    if handler is None:
        return False, f"error: unknown tool {name}", []
    try:
        result = handler(root, arguments if isinstance(arguments, dict) else {})
        if isinstance(result, dict):
            text = truncate(str(result.get("text") or ""))
            attachments = result.get("attachments") or []
            return True, text, attachments
        return True, truncate(str(result)), []
    except ToolError as exc:
        return False, f"error: {exc}", []
    except Exception as exc:
        return False, f"error: {type(exc).__name__}: {exc}", []
