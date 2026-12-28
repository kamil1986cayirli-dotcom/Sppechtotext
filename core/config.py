import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

API_KEY = os.getenv("API_KEY", "")
BOARD_PASSWORD = os.getenv("BOARD_PASSWORD", "")
DATABASE_PATH = Path(os.getenv("DATABASE_PATH") or ROOT / "data" / "jobs.db")
COMPLAINT_SENDER = os.getenv("COMPLAINT_SENDER", "cozummerkezi@ibb.gov.tr").lower()

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "120"))

ORGANIZATION = os.getenv("ORGANIZATION", "Kurumumuz")
AUTO_APPROVE = os.getenv("AUTO_APPROVE", "false").lower() == "true"
