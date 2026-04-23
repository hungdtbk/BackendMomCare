import os
from pathlib import Path
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    host: str = os.getenv("FLASK_HOST", "0.0.0.0")
    port: int = int(os.getenv("FLASK_PORT", "5000"))
    debug: bool = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    base_dir: str = str(Path(__file__).resolve().parent.parent)
    firebase_credentials_path: str = os.getenv(
        "SERVICE_ACCOUNT_KEY_PATH",
        "serviceAccountKey.json",
    )
    make_api_key: str = os.getenv("MAKE_API_KEY", "Momcare_SECRET_2026")
    schedules_file_path: str = os.getenv(
        "SCHEDULES_FILE_PATH",
        str(Path(__file__).resolve().parent.parent / "schedules.json"),
    )
    dispatch_state_file_path: str = os.getenv(
        "DISPATCH_STATE_FILE_PATH",
        "/tmp/notification_dispatch_state.json",
    )
    fcm_topic_prefix: str = os.getenv("FCM_TOPIC_PREFIX", "topic_")
    default_language: str = os.getenv("DEFAULT_LANGUAGE", "en")
