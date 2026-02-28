from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env")
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = BASE_DIR / "uploads"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = DATA_DIR / "app.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

MAX_TEXT_LENGTH = 2000
MAX_FILE_SIZE = 25 * 1024 * 1024
ALLOWED_CONTENT_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "video/mp4",
}

SEED_CHANNELS = ["Line 1", "Line 2", "Line 3", "Line 4", "Line 5"]

JWT_SECRET = os.getenv("JWT_SECRET", "change-this-in-production")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "480"))

DEFAULT_ADMIN_USERNAME = os.getenv("DEFAULT_ADMIN_USERNAME", "admin")
DEFAULT_ADMIN_PASSWORD = os.getenv("DEFAULT_ADMIN_PASSWORD", "admin703255")
DEFAULT_CONTROLLER_USERNAME = os.getenv("DEFAULT_CONTROLLER_USERNAME", "controller")
DEFAULT_CONTROLLER_PASSWORD = os.getenv("DEFAULT_CONTROLLER_PASSWORD", "controller703255")
DEFAULT_TERMINAL_USERNAME = os.getenv("DEFAULT_TERMINAL_USERNAME", "terminal")
DEFAULT_TERMINAL_PASSWORD = os.getenv("DEFAULT_TERMINAL_PASSWORD", "terminal703255")
