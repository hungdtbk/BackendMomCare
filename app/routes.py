from functools import wraps

from flask import Blueprint, current_app, jsonify, request

from .security import is_valid_api_key
from .services import JobNotFoundError, PayloadValidationError


webhook_bp = Blueprint("webhook", __name__)


def require_api_key(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        expected_api_key = current_app.config["MAKE_API_KEY"]
        request_api_key = request.headers.get("X-API-KEY", "")

        if not is_valid_api_key(request_api_key, expected_api_key):
            return jsonify({"error": "Unauthorized"}), 401

        return view_func(*args, **kwargs)

    return wrapped


@webhook_bp.post("/webhook/notifications")
@require_api_key
def handle_notifications_webhook():
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    notification_service = current_app.extensions["notification_service"]
    try:
        response_body = notification_service.handle_request(payload)
    except PayloadValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        current_app.logger.exception(
            "Unhandled error while processing notification webhook"
        )
        return jsonify({"error": "Internal server error.", "details": str(exc)}), 500

    return jsonify(response_body), 200


@webhook_bp.get("/schedules")
@require_api_key
def get_schedules():
    notification_service = current_app.extensions["notification_service"]
    try:
        result = notification_service.list_schedules()
    except PayloadValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result), 200


@webhook_bp.post("/jobs/process-scheduled")
@require_api_key
def process_scheduled_jobs():
    notification_service = current_app.extensions["notification_service"]
    force = request.args.get("force", "").strip().lower() in {"1", "true", "yes"}
    timezones = [
        item.strip()
        for item in request.args.get("timezones", "").split(",")
        if item.strip()
    ]
    schedule_ids = [
        item.strip()
        for item in request.args.get("schedule_ids", "").split(",")
        if item.strip()
    ]
    try:
        result = notification_service.process_due_notifications(
            force=force,
            timezones=timezones or None,
            schedule_ids=schedule_ids or None,
        )
    except PayloadValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result), 200


@webhook_bp.post("/jobs/clear-scheduled")
@require_api_key
def clear_scheduled_jobs():
    notification_service = current_app.extensions["notification_service"]
    result = notification_service.clear_scheduler_state()
    return jsonify(result), 200


@webhook_bp.route("/jobs/status", methods=["GET", "DELETE"])
@require_api_key
def jobs_status():
    notification_service = current_app.extensions["notification_service"]

    if request.method == "GET":
        limit_raw = request.args.get("limit", "100").strip()
        try:
            limit = int(limit_raw)
        except ValueError:
            return jsonify({"error": "Query parameter 'limit' must be an integer."}), 400

        try:
            result = notification_service.get_jobs_status(
                limit=limit,
                job_id=request.args.get("id") or request.args.get("job_id"),
                schedule_id=request.args.get("schedule_id")
                or request.args.get("notification_id"),
                status=request.args.get("status"),
            )
        except PayloadValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(result), 200

    try:
        result = notification_service.delete_job(
            job_id=request.args.get("id") or request.args.get("job_id") or "",
        )
    except PayloadValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except JobNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404

    return jsonify(result), 200
