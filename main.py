import json
import logging

from firebase_functions import https_fn, scheduler_fn

from app.runtime import get_notification_service, get_settings
from app.security import is_valid_api_key
from app.services import JobNotFoundError, PayloadValidationError


LOGGER = logging.getLogger(__name__)


def _json_response(body: dict, status: int = 200) -> https_fn.Response:
    return https_fn.Response(
        json.dumps(body, ensure_ascii=False),
        status=status,
        mimetype="application/json",
    )


@https_fn.on_request()
def health(req: https_fn.Request) -> https_fn.Response:
    if req.method != "GET":
        return _json_response({"error": "Method not allowed."}, status=405)

    settings = get_settings()
    notification_service = get_notification_service()
    return _json_response(
        {
            "status": "ok",
            "delivery_mode": "timezone_multilingual_json_schedule",
            "scheduler_timezone": "UTC",
            "scheduling_mode": "json_schedule_file_global_timezone_fanout",
            "timezone_mode": "canonical_iana_topics",
            "global_timezone_count": len(
                notification_service.timezone_resolver.list_target_timezones()
            ),
            "topic_pattern": f"{settings.fcm_topic_prefix}<timezone_key>",
            "schedules_file": settings.schedules_file_path,
            "state_file": settings.dispatch_state_file_path,
        }
    )


@https_fn.on_request()
def notifications_webhook(req: https_fn.Request) -> https_fn.Response:
    if req.method != "POST":
        return _json_response({"error": "Method not allowed."}, status=405)

    settings = get_settings()
    request_api_key = req.headers.get("X-API-KEY", "")
    if not is_valid_api_key(request_api_key, settings.make_api_key):
        return _json_response({"error": "Unauthorized"}, status=401)

    payload = req.get_json(silent=True)
    if payload is None:
        return _json_response({"error": "Request body must be valid JSON."}, status=400)

    try:
        response_body = get_notification_service().handle_request(payload)
    except PayloadValidationError as exc:
        return _json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        LOGGER.exception("Unhandled error while processing notifications_webhook")
        return _json_response(
            {"error": "Internal server error.", "details": str(exc)},
            status=500,
        )

    return _json_response(response_body, status=200)


@https_fn.on_request()
def clear_scheduled_state(req: https_fn.Request) -> https_fn.Response:
    if req.method != "POST":
        return _json_response({"error": "Method not allowed."}, status=405)

    settings = get_settings()
    request_api_key = req.headers.get("X-API-KEY", "")
    if not is_valid_api_key(request_api_key, settings.make_api_key):
        return _json_response({"error": "Unauthorized"}, status=401)

    result = get_notification_service().clear_scheduler_state()
    return _json_response(result, status=200)


@https_fn.on_request()
def jobs_status(req: https_fn.Request) -> https_fn.Response:
    settings = get_settings()
    request_api_key = req.headers.get("X-API-KEY", "")
    if not is_valid_api_key(request_api_key, settings.make_api_key):
        return _json_response({"error": "Unauthorized"}, status=401)

    notification_service = get_notification_service()
    if req.method == "GET":
        limit_raw = str(req.args.get("limit", "100")).strip()
        try:
            limit = int(limit_raw)
        except ValueError:
            return _json_response(
                {"error": "Query parameter 'limit' must be an integer."},
                status=400,
            )

        try:
            result = notification_service.get_jobs_status(
                limit=limit,
                job_id=req.args.get("id") or req.args.get("job_id"),
                schedule_id=req.args.get("schedule_id")
                or req.args.get("notification_id"),
                status=req.args.get("status"),
            )
        except PayloadValidationError as exc:
            return _json_response({"error": str(exc)}, status=400)
        return _json_response(result, status=200)

    if req.method == "DELETE":
        try:
            result = notification_service.delete_job(
                job_id=req.args.get("id") or req.args.get("job_id") or "",
            )
        except PayloadValidationError as exc:
            return _json_response({"error": str(exc)}, status=400)
        except JobNotFoundError as exc:
            return _json_response({"error": str(exc)}, status=404)
        return _json_response(result, status=200)

    return _json_response({"error": "Method not allowed."}, status=405)


@scheduler_fn.on_schedule(schedule="* * * * *", timezone=scheduler_fn.Timezone("UTC"))
def dispatch_scheduled_notifications(event: scheduler_fn.ScheduledEvent) -> None:
    LOGGER.info(
        "scheduler_event=%s",
        json.dumps(
            {
                "event": "dispatcher_started",
                "schedule_time_utc": event.schedule_time.isoformat(),
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    result = get_notification_service().process_due_notifications()
    LOGGER.info(
        "scheduler_event=%s",
        json.dumps(
            {
                "event": "dispatcher_finished",
                "checked_at_utc": result["checked_at_utc"],
                "force": result["force"],
                "schedule_ids": result["schedule_ids"],
                "timezones": result["timezones"],
                "schedule_count": result["schedule_count"],
                "scanned": result["scanned"],
                "due": result["due"],
                "processed_count": len(result["processed"]),
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
