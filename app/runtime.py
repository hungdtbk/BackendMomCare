from functools import lru_cache

from .config import Settings
from .firebase_client import initialize_firebase
from .services import NotificationService


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def get_notification_service() -> NotificationService:
    settings = get_settings()
    firebase_app = initialize_firebase(settings.firebase_credentials_path)
    return NotificationService(
        firebase_app=firebase_app,
        schedules_file_path=settings.schedules_file_path,
        state_file_path=settings.dispatch_state_file_path,
        topic_prefix=settings.fcm_topic_prefix,
        default_language=settings.default_language,
    )
