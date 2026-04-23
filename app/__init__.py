import logging

from flask import Flask, jsonify

from .routes import webhook_bp
from .runtime import get_notification_service, get_settings


def create_app() -> Flask:
    settings = get_settings()
    _configure_logging(settings.debug)

    app = Flask(__name__)
    app.config.update(
        HOST=settings.host,
        PORT=settings.port,
        DEBUG=settings.debug,
        MAKE_API_KEY=settings.make_api_key,
        JSON_SORT_KEYS=False,
    )

    notification_service = get_notification_service()
    global_timezone_count = len(
        notification_service.timezone_resolver.list_target_timezones()
    )

    app.extensions["notification_service"] = notification_service

    app.register_blueprint(webhook_bp)

    @app.get("/health")
    def healthcheck():
        return jsonify(
            {
                "status": "ok",
                "delivery_mode": "timezone_multilingual_json_schedule",
                "scheduler_timezone": "UTC",
                "scheduling_mode": "json_schedule_file_global_timezone_fanout",
                "timezone_mode": "canonical_iana_topics",
                "global_timezone_count": global_timezone_count,
                "topic_pattern": f"{settings.fcm_topic_prefix}<timezone_key>",
                "schedules_file": settings.schedules_file_path,
                "state_file": settings.dispatch_state_file_path,
            }
        )

    return app


def _configure_logging(debug: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
