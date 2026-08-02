from pydantic import BaseModel
from dotenv import load_dotenv
from pathlib import Path
import os


_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(override=False)


class Settings(BaseModel):
    app_name: str = os.getenv("APP_NAME", "Knowledge Capture Dashboard")
    app_host: str = os.getenv("APP_HOST", "127.0.0.1")
    app_port: int = int(os.getenv("APP_PORT", "8000"))
    mongo_uri: str = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017/knowledge_db")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


settings = Settings()
