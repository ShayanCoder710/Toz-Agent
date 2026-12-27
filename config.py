import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

SECRET_KEY = os.environ.get("TOZ_SECRET_KEY", "toz-local-dev-secret")
SQLALCHEMY_DATABASE_URI = os.environ.get(
    "TOZ_DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'toz.db'}"
)
SQLALCHEMY_TRACK_MODIFICATIONS = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

HOST = "127.0.0.1"
PORT = 7171

DEFAULT_BASE_URL = os.environ.get("TOZ_BASE_URL", "")
DEFAULT_API_KEY = os.environ.get("TOZ_API_KEY", "")
DEFAULT_MODEL = os.environ.get("TOZ_MODEL", "")
DEFAULT_WORKSPACE = os.environ.get("TOZ_WORKSPACE", str(BASE_DIR))

TOOL_TIMEOUT = 120
MAX_TOOL_ROUNDS = 16
MAX_RESULT_CHARS = 12000
