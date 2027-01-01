import os
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def data_dir():
    override = os.environ.get("TOZ_DATA_DIR") or os.environ.get("TOZ_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if (BASE_DIR / ".git").exists() or (BASE_DIR.parent / "pyproject.toml").is_file():
        return BASE_DIR
    return Path.home() / ".toz"


DATA_DIR = data_dir()
(DATA_DIR / "instance").mkdir(parents=True, exist_ok=True)

SECRET_KEY = os.environ.get("TOZ_SECRET_KEY") or os.environ.get("SECRET_KEY", "toz-local-dev-secret-" + str(uuid.uuid4())[:8])
SQLALCHEMY_DATABASE_URI = os.environ.get(
    "TOZ_DATABASE_URL", f"sqlite:///{DATA_DIR / 'instance' / 'toz.db'}"
)
SQLALCHEMY_TRACK_MODIFICATIONS = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

HOST = "127.0.0.1"
PORT = 7171

DEFAULT_BASE_URL = os.environ.get("TOZ_BASE_URL", "")
DEFAULT_API_KEY = os.environ.get("TOZ_API_KEY", "")
DEFAULT_MODEL = os.environ.get("TOZ_MODEL", "")
DEFAULT_WORKSPACE = os.environ.get("TOZ_WORKSPACE", str(DATA_DIR))

TOOL_TIMEOUT = 120
MAX_TOOL_ROUNDS = 300
MAX_RESULT_CHARS = 6000
MAX_TOOL_OUTPUT_CHARS = 5000
OLD_TOOL_OUTPUT_CHARS = 800
RECENT_TOOL_OUTPUTS = 2
MAX_HISTORY_MESSAGES = 16
COMPACT_AFTER_MESSAGES = 14
COMPACT_AFTER_CHARS = 24000
KEEP_RECENT_MESSAGES = 6
SUMMARY_MAX_CHARS = 4000
MAX_IMAGE_BYTES = 5 * 1024 * 1024
AUTO_FORMAT = os.environ.get("TOZ_FORMATTER", "auto").strip().lower()

MEMORY_DIR = str(DATA_DIR / "instance" / "memories")
MEMORY_MAX_CHARS = 2200
USER_MAX_CHARS = 1375
LESSON_MAX_CHARS = 6000
LESSON_MAX_COUNT = 40
LESSON_MIN_CHARS = 30
LESSON_IN_PROMPT_CHARS = 3000
RECALL_LIMIT = 5
LEARN_ENABLED = os.environ.get("TOZ_LEARN", "1").strip().lower() not in ("0", "false", "no", "off")
LEARN_EVERY = 3
REFLECTION_MAX_TOKENS = 400
UPLOAD_DIR = str(DATA_DIR / "instance" / "uploads")
MAX_CHAT_IMAGES = 4

APPROVAL_TIMEOUT = 180
CLARIFY_TIMEOUT = 600

# 16 kHz 16-bit mono speech, at most 30 seconds per voice message
VOICE_MAX_PCM_BYTES = 16000 * 2 * 30

EFFORT_LEVELS = ("low", "medium", "high", "max", "ultra")
DEFAULT_EFFORT = os.environ.get("TOZ_EFFORT", "medium").strip().lower()
if DEFAULT_EFFORT not in EFFORT_LEVELS:
    DEFAULT_EFFORT = "medium"

IMAGE_MODEL = os.environ.get("TOZ_IMAGE_MODEL", "")
TTS_MODEL = os.environ.get("TOZ_TTS_MODEL", "")
VIDEO_MODEL = os.environ.get("TOZ_VIDEO_MODEL", "")
# Local Stable Diffusion model used when the server has no image model
SD_MODEL = os.environ.get("TOZ_SD_MODEL", "runwayml/stable-diffusion-v1-5")

# UI limits
TITLE_MAX_CHARS = 120
TITLE_DISPLAY_MAX = 42
SUMMARY_INPUT_MAX_CHARS = 16000
COMPACT_BODY_MAX_CHARS = 1500
QUEUE_CONTENT_MAX_CHARS = 8000
USER_MESSAGE_MAX_CHARS = 2000
TOKEN_SANITY_LIMIT = 2 ** 31
API_KEY_MAX_CHARS = 500
MODEL_MAX_CHARS = 200
