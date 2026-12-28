import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent

if sys.platform.startswith("win"):
    python = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if not python.exists():
        python = ROOT / ".venv" / "Scripts" / "python.exe"
else:
    python = ROOT / ".venv" / "bin" / "python"

if not python.exists():
    python = Path(sys.executable)

process = subprocess.Popen(
    [str(python), str(ROOT / "app.py")],
    cwd=str(ROOT),
)

time.sleep(2)
webbrowser.open("http://127.0.0.1:7171")

try:
    process.wait()
except KeyboardInterrupt:
    process.terminate()