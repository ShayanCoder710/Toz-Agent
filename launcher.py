import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
URL = "http://127.0.0.1:7171"


def server_is_running():
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", 7171)) == 0


def find_python():
    candidates = []
    if sys.platform.startswith("win"):
        candidates = [
            ROOT / ".venv" / "Scripts" / "pythonw.exe",
            ROOT / ".venv" / "Scripts" / "python.exe",
        ]
    else:
        candidates = [ROOT / ".venv" / "bin" / "python"]
    for path in candidates:
        if path.exists():
            return path
    return Path(sys.executable)


process = None
if not server_is_running():
    process = subprocess.Popen([str(find_python()), str(ROOT / "app.py")], cwd=str(ROOT))

for _ in range(40):
    if server_is_running():
        break
    time.sleep(0.25)

webbrowser.open(URL)

if process is not None:
    try:
        process.wait()
    except KeyboardInterrupt:
        process.terminate()