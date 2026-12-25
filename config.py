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

# ⬇⬇ نقطهٔ اتصال مدل — نفرِ سازندهٔ مدل این بخش را پر می‌کند
MODEL_NAME = os.environ.get("TOZ_MODEL_NAME", "")
MODEL_BASE_URL = os.environ.get("TOZ_MODEL_BASE_URL", "")
MODEL_API_KEY = os.environ.get("TOZ_MODEL_API_KEY", "")
# ⬆⬆ پایان نقطهٔ اتصال مدل
