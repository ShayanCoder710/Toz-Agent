import importlib.util
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
URL = "http://127.0.0.1:7171"
REPO = "https://github.com/ShayanCoder710/Toz-Agent.git"

USAGE = """Toz Agent

Usage: toz [command]

Commands:
  toz            Start Toz and open the browser
  toz help       Show this help
  toz update     Update Toz to the latest version
  toz doctor     Check the tools Toz needs
  toz voice      Download the small voice models (fa and en)
  toz uninstall  Show how to remove Toz and its data"""


def server_is_running():
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", 7171)) == 0


def data_dir():
    if str(PACKAGE_DIR) not in sys.path:
        sys.path.insert(0, str(PACKAGE_DIR))
    import config

    return config.DATA_DIR


def launch():
    process = None
    if not server_is_running():
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            item for item in (str(PACKAGE_DIR), env.get("PYTHONPATH", "")) if item
        )
        process = subprocess.Popen([sys.executable, str(PACKAGE_DIR / "app.py")], env=env)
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


def run_doctor():
    script = PACKAGE_DIR / "scripts" / "doctor.py"
    if not script.is_file():
        print("scripts/doctor.py was not found")
        return 1
    return subprocess.call([sys.executable, str(script)])


def run_update():
    if importlib.util.find_spec("pip") is None:
        print("pip is not available in this Python.")
        print("Update Toz with the tool that installed it, for example: pipx upgrade toz-agent")
        return 1
    return subprocess.call(
        [sys.executable, "-m", "pip", "install", "--upgrade", "git+" + REPO]
    )


def run_voice():
    script = PACKAGE_DIR / "scripts" / "voice_models.py"
    if not script.is_file():
        print("scripts/voice_models.py was not found")
        return 1
    return subprocess.call([sys.executable, str(script)] + sys.argv[2:])


def run_uninstall():
    print("To uninstall Toz with pip:")
    print(f"  {sys.executable} -m pip uninstall toz-agent")
    data = data_dir()
    if data.is_dir():
        print(f"Chat history, settings and memory stay in: {data}")
        print("Delete that folder by hand to remove them.")
    return 0


def main():
    args = sys.argv[1:]
    command = args[0].lower() if args else ""
    if command == "":
        launch()
    elif command in ("help", "--help", "-h"):
        print(USAGE)
    elif command == "update":
        return run_update()
    elif command == "doctor":
        return run_doctor()
    elif command == "voice":
        return run_voice()
    elif command == "uninstall":
        return run_uninstall()
    else:
        print("Unknown command: " + args[0])
        print("")
        print(USAGE)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
