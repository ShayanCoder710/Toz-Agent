import importlib
import os
import shutil
import subprocess
import sys

UNICODE = "utf" in ((sys.stdout.encoding or "").lower())
COLOR = sys.stdout.isatty() and os.name != "nt" and os.environ.get("NO_COLOR") is None
SYMBOLS = {"ok": "✓", "missing": "✗", "optional": "○"} if UNICODE else {"ok": "ok", "missing": "!!", "optional": "--"}
COLORS = {"ok": "\033[32m", "missing": "\033[31m", "optional": "\033[33m"}
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"
ROWS = []


def paint(text, code):
    if not COLOR:
        return text
    return f"{code}{text}{RESET}"


def run(cmd, env=None):
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=30, env=env
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return (proc.stdout or proc.stderr or "").strip()


def section(title):
    print("")
    print(paint(title, BOLD))


def record(label, status, detail=""):
    ROWS.append((status, label, detail))
    symbol = SYMBOLS[status]
    plain_symbol = symbol.ljust(1 if UNICODE else 2)
    head = paint(plain_symbol, COLORS[status])
    text = f"  {head} {label:<18}"
    if detail:
        text += "  " + paint(detail, DIM)
    print(text.rstrip())


def ok(label, detail=""):
    record(label, "ok", detail)


def missing(label, detail=""):
    record(label, "missing", detail)


def optional(label, detail=""):
    record(label, "optional", detail)


def check_python():
    section("Runtime")
    version = ".".join(str(part) for part in sys.version_info[:3])
    ok("Python", version)
    modules = [
        "flask",
        "flask_socketio",
        "flask_sqlalchemy",
        "docx",
        "pptx",
        "pypdf",
        "reportlab",
        "arabic_reshaper",
        "bidi",
    ]
    absent = []
    for name in modules:
        try:
            importlib.import_module(name)
        except Exception:
            absent.append(name)
    if absent:
        missing("Python packages", "missing: " + ", ".join(absent) + " - run: toz update")
    else:
        ok("Python packages")


def check_git():
    if shutil.which("git"):
        ok("git")
    else:
        missing("git", "toz update needs git")


def check_shell():
    if os.name == "nt":
        shell = shutil.which("pwsh") or shutil.which("powershell")
        if shell:
            ok("Shell", os.path.basename(shell))
        else:
            ok("Shell", "cmd")
        return
    if shutil.which("bash"):
        ok("Shell", "bash")
    else:
        missing("Shell", "bash is needed for run_command")


def node_env():
    env = dict(os.environ)
    npm = shutil.which("npm")
    if npm:
        root = run([npm, "root", "-g"])
        if root:
            old = env.get("NODE_PATH", "")
            env["NODE_PATH"] = os.pathsep.join(item for item in (root, old) if item)
    return env


def check_voice():
    section("Voice chat")
    try:
        import vosk  # noqa: F401
    except Exception:
        optional("Vosk", "speech to text: pip install -r requirements-voice.txt")
    else:
        ok("Vosk", "speech to text")
    if shutil.which("piper"):
        ok("Piper", "text to speech")
    elif shutil.which("espeak-ng") or shutil.which("espeak"):
        ok("eSpeak", "text to speech")
    else:
        optional("Piper", "text to speech: pip install -r requirements-voice.txt")


def check_node():
    section("Browser")
    node = shutil.which("node")
    if not node:
        missing("Node.js", "the browser tool needs node")
        missing("Playwright", "install Node.js first")
        missing("Browser", "install Chrome or Chromium first")
        return
    env = node_env()
    ok("Node.js", run([node, "--version"], env) or "")
    probe = run(
        [
            node,
            "-e",
            "const p = require('playwright');"
            "const fs = require('fs');"
            "const exe = p.chromium.executablePath();"
            "console.log(fs.existsSync(exe) ? exe : '');",
        ],
        env,
    )
    if probe is None:
        missing("Playwright", "run: npm install -g playwright")
    else:
        ok("Playwright")
    browser = probe or system_browser()
    if probe:
        ok("Browser", "Playwright Chromium")
    elif browser:
        ok("Browser", browser)
    else:
        missing("Browser", "install Chrome or run: npx playwright install chromium")


def system_browser():
    candidates = []
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            candidates.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
            candidates.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    elif sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            ]
        )
    else:
        candidates.extend(
            [
                "/usr/bin/chromium",
                "/usr/bin/chromium-browser",
                "/usr/bin/google-chrome",
                "/usr/bin/google-chrome-stable",
            ]
        )
        for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
    for item in candidates:
        if item and os.path.isfile(item):
            return item
    return ""


def check_speech():
    section("Speech and media")
    engines = []
    if os.name == "nt":
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        if powershell:
            engines.append(os.path.basename(powershell))
    else:
        for name in ("espeak-ng", "espeak", "pico2wave", "say"):
            found = shutil.which(name)
            if found:
                engines.append(name)
    if engines:
        ok("Speech engine", engines[0])
    else:
        missing("Speech engine", "only a speech model on the server can make audio")
    if shutil.which("ffmpeg"):
        ok("ffmpeg", "converts speech to mp3")
    else:
        optional("ffmpeg", "speech stays as wav")


def summary():
    counts = {"ok": 0, "missing": 0, "optional": 0}
    for status, _, _ in ROWS:
        counts[status] += 1
    rule = "─" * 10 if UNICODE else "-" * 10
    print("")
    print(paint(rule, DIM))
    text = f"{counts['ok']} ok, {counts['missing']} missing, {counts['optional']} optional"
    print(paint(text, BOLD))
    issues = [(label, detail) for status, label, detail in ROWS if status == "missing"]
    if issues:
        print("")
        print("Needs attention:")
        for label, detail in issues:
            suffix = f" - {detail}" if detail else ""
            print(f"  {paint(SYMBOLS['missing'], COLORS['missing'])} {label}{suffix}")


def main():
    ROWS.clear()
    print(paint("Toz doctor", BOLD))
    check_python()
    check_git()
    check_shell()
    check_voice()
    check_node()
    check_speech()
    summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
