import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("Не задана переменная окружения BOT_TOKEN")

DB_PATH = BASE_DIR / "bot.db"
CANDIDATES_PATH = BASE_DIR / "candidates.json"
LEGACY_VOTES_PATH = BASE_DIR / "votes.json"
LEGACY_STATE_PATH = BASE_DIR / "state.json"

ALLOWED_ADMINS = {
    u.strip() for u in os.getenv("ALLOWED_ADMINS", "").split(",") if u.strip()
}
