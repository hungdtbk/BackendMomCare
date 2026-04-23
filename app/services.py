import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from firebase_admin import App, exceptions, messaging

from .schedule_store import JsonScheduleStore, ScheduleStoreError
from .timezone_resolver import CanonicalTimezoneResolver, TimezoneResolverError


LOGGER = logging.getLogger(__name__)
TOPIC_PATTERN = re.compile(r"^[a-zA-Z0-9\-_.~%]+$")
TIMEZONE_TOPIC_SEGMENT_PATTERN = re.compile(r"[^a-z0-9]+")
TIME_ONLY_PATTERNS = ("%H:%M:%S", "%H:%M")
DATETIME_PATTERNS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
)
GLOBAL_TIMEZONE_MARKERS = {"", "*", "all", "global"}
SAFE_FCM_DATA_BYTES = 3500
MAX_LOCALIZED_VARIANTS = 10
REQUIRED_LANGUAGE_CODES = (
    "en",
    "vi",
    "fil",
    "it",
    "pt",
    "ko",
    "ar",
    "ja",
    "tr",
    "in",
    "zh",
    "hi",
    "es",
)


class PayloadValidationError(ValueError):
    pass


class JobNotFoundError(LookupError):
    pass


@dataclass(frozen=True)
class NotificationSchedule:
    schedule_id: str
    enabled: bool
    target_scope: str
    timezone_name: str | None
    schedule_type: str
    daily_times: tuple[time, ...]
    once_local: datetime | None
    default_language: str
    localized_content: dict[str, dict[str, tuple[str, ...]]]
    extra_data: dict[str, str]

    def to_dict(self, global_timezone_count: int) -> dict[str, Any]:
        return {
            "id": self.schedule_id,
            "enabled": self.enabled,
            "target_scope": self.target_scope,
            "timezone": self.timezone_name,
            "topic_pattern": (
                "topic_<timezone_key>"
                if self.target_scope == "global"
                else f"topic_{self.timezone_key}"
            ),
            "target_timezones_count": (
                global_timezone_count if self.target_scope == "global" else 1
            ),
            "when": self.when_payload,
            "default_language": self.default_language,
            "languages": sorted(self.localized_content),
            "localized_content": serialize_localized_content(self.localized_content),
            "data": self.extra_data,
        }

    @property
    def timezone_key(self) -> str | None:
        if self.timezone_name is None:
            return None
        return topic_timezone_key(self.timezone_name)

    @property
    def when_payload(self) -> dict[str, Any]:
        if self.schedule_type == "daily" and self.daily_times:
            return {
                "type": "daily",
                "time": ", ".join(
                    format_time_value(daily_time) for daily_time in self.daily_times
                ),
            }
        if self.schedule_type == "once" and self.once_local is not None:
            return {
                "type": "once",
                "datetime": self.once_local.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        return {"type": self.schedule_type}


@dataclass(frozen=True)
class DispatchWindow:
    schedule: NotificationSchedule
    target_timezone_name: str
    target_timezone_key: str
    topic: str
    topics: tuple[str, ...]
    local_now: datetime
    scheduled_for_local: datetime
    scheduled_for_utc: datetime
    dispatch_key: str
    force: bool


class NotificationService:
    def __init__(
        self,
        firebase_app: App,
        schedules_file_path: str,
        state_file_path: str,
        topic_prefix: str,
        default_language: str,
    ) -> None:
        self.firebase_app = firebase_app
        self.topic_prefix = topic_prefix
        self.default_language = default_language.strip().lower() or "en"
        self.store = JsonScheduleStore(
            schedules_file_path=schedules_file_path,
            state_file_path=state_file_path,
        )
        self.timezone_resolver = CanonicalTimezoneResolver()

    def handle_request(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise PayloadValidationError("Request body must be a JSON object.")

        raw_schedule_id = payload.get("schedule_id")
        raw_schedule_ids = payload.get("schedule_ids")
        if raw_schedule_id is None and raw_schedule_ids is None:
            raise PayloadValidationError(
                "Body must include 'schedule_id' or 'schedule_ids'."
            )

        schedule_ids: list[str] = []
        if raw_schedule_id is not None:
            schedule_ids.append(str(raw_schedule_id).strip())
        if raw_schedule_ids is not None:
            if not isinstance(raw_schedule_ids, list):
                raise PayloadValidationError("Field 'schedule_ids' must be an array.")
            schedule_ids.extend(str(item).strip() for item in raw_schedule_ids)

        normalized_schedule_ids = [item for item in schedule_ids if item]
        if not normalized_schedule_ids:
            raise PayloadValidationError(
                "Field 'schedule_id' or 'schedule_ids' must not be empty."
            )

        timezones = payload.get("timezones")
        if timezones is not None and not isinstance(timezones, list):
            raise PayloadValidationError("Field 'timezones' must be an array.")

        force = bool(payload.get("force", True))
        result = self.process_due_notifications(
            force=force,
            schedule_ids=normalized_schedule_ids,
            timezones=[
                str(item).strip()
                for item in (timezones or [])
                if str(item).strip()
            ]
            or None,
        )
        result["requested_schedule_ids"] = normalized_schedule_ids
        return result

    def list_schedules(self) -> dict[str, Any]:
        schedules = self._load_schedules()
        global_timezone_count = len(self.timezone_resolver.list_target_timezones())
        return {
            "status": "ok",
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "schedules_file": str(self.store.schedules_path),
            "global_timezone_count": global_timezone_count,
            "count": len(schedules),
            "schedules": [
                schedule.to_dict(global_timezone_count=global_timezone_count)
                for schedule in schedules
            ],
        }

    def clear_scheduler_state(self) -> dict[str, Any]:
        deleted_dispatches = self.store.clear_dispatch_state()
        return {
            "status": "ok",
            "deleted_dispatches": deleted_dispatches,
            "state_file": str(self.store.state_path),
        }

    def get_jobs_status(
        self,
        limit: int = 100,
        job_id: str | None = None,
        schedule_id: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        normalized_limit = self._normalize_limit(limit)
        normalized_job_id = str(job_id or "").strip() or None
        normalized_schedule_id = str(schedule_id or "").strip() or None
        normalized_status = str(status or "").strip().lower() or None

        dispatches = self.store.list_dispatches()
        if normalized_job_id is not None:
            dispatches = [
                item
                for item in dispatches
                if str(item.get("dispatch_key") or "") == normalized_job_id
            ]
        if normalized_schedule_id is not None:
            dispatches = [
                item
                for item in dispatches
                if str(item.get("schedule_id") or "") == normalized_schedule_id
            ]
        if normalized_status is not None:
            dispatches = [
                item
                for item in dispatches
                if str(item.get("status") or "").lower() == normalized_status
            ]

        dispatches.sort(
            key=lambda item: str(item.get("updated_at_utc") or ""),
            reverse=True,
        )
        dispatches = dispatches[:normalized_limit]

        summary: dict[str, int] = {}
        for item in dispatches:
            item_status = str(item.get("status") or "").lower()
            summary[item_status] = summary.get(item_status, 0) + 1

        return {
            "status": "ok",
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "state_file": str(self.store.state_path),
            "count": len(dispatches),
            "filters": {
                "id": normalized_job_id,
                "schedule_id": normalized_schedule_id,
                "status": normalized_status,
                "limit": normalized_limit,
            },
            "summary": summary,
            "dispatches": dispatches,
        }

    def delete_job(self, job_id: str) -> dict[str, Any]:
        normalized_job_id = str(job_id).strip()
        if not normalized_job_id:
            raise PayloadValidationError("Query parameter 'id' is required.")

        deleted = self.store.delete_dispatch(normalized_job_id)
        if deleted is None:
            raise JobNotFoundError(f"Dispatch '{normalized_job_id}' was not found.")

        return {
            "status": "ok",
            "deleted_dispatch": deleted,
            "state_file": str(self.store.state_path),
        }

    def process_due_notifications(
        self,
        now_utc: datetime | None = None,
        force: bool = False,
        schedule_ids: list[str] | None = None,
        timezones: list[str] | None = None,
    ) -> dict[str, Any]:
        reference_now = now_utc or datetime.now(timezone.utc)
        schedules = self._filter_schedules(
            schedules=self._load_schedules(),
            schedule_ids=schedule_ids,
        )
        timezone_filter = self._normalize_timezones(timezones) if timezones else None

        processed: list[dict[str, Any]] = []
        scanned_dispatch_targets = 0
        due_count = 0

        for schedule in schedules:
            for target_timezone_name in self._resolve_schedule_target_timezones(
                schedule=schedule,
                timezone_filter=timezone_filter,
            ):
                scanned_dispatch_targets += (
                    len(schedule.daily_times) if schedule.schedule_type == "daily" else 1
                )
                dispatch_windows = self._resolve_dispatch_windows(
                    schedule=schedule,
                    target_timezone_name=target_timezone_name,
                    now_utc=reference_now,
                    force=force,
                )
                if not dispatch_windows:
                    continue

                for dispatch_window in dispatch_windows:
                    due_count += 1
                    self._log_dispatch_event(
                        logging.INFO,
                        "dispatch_due",
                        dispatch_window,
                    )
                    metadata = {
                        "schedule_id": schedule.schedule_id,
                        "schedule_scope": schedule.target_scope,
                        "timezone": dispatch_window.target_timezone_name,
                        "topic": dispatch_window.topic,
                        "topics": list(dispatch_window.topics),
                        "scheduled_time_utc": dispatch_window.scheduled_for_utc.isoformat(),
                        "scheduled_time_local": dispatch_window.scheduled_for_local.strftime(
                            "%Y-%m-%d %H:%M:%S"
                        ),
                        "force": force,
                    }

                    if not force and not self.store.claim_dispatch(
                        dispatch_key=dispatch_window.dispatch_key,
                        metadata=metadata,
                        now_utc=reference_now,
                    ):
                        processed.append(
                            {
                                **metadata,
                                "dispatch_key": dispatch_window.dispatch_key,
                                "status": "skipped",
                                "reason": "already_processed",
                            }
                        )
                        self._log_dispatch_event(
                            logging.INFO,
                            "dispatch_skipped",
                            dispatch_window,
                            status="skipped",
                            reason="already_processed",
                        )
                        continue

                    if force:
                        self.store.claim_dispatch(
                            dispatch_key=dispatch_window.dispatch_key,
                            metadata=metadata,
                            now_utc=reference_now,
                        )

                    try:
                        send_result = self._send_schedule(dispatch_window)
                        status = "sent"
                    except (
                        PayloadValidationError,
                        ValueError,
                        exceptions.FirebaseError,
                    ) as exc:
                        self._log_dispatch_exception(
                            "dispatch_failed",
                            dispatch_window,
                            status="failed",
                            error=str(exc),
                        )
                        send_result = {
                            "status": "failed",
                            "error": str(exc),
                            "topic": dispatch_window.topic,
                        }
                        status = "failed"
                    except Exception as exc:
                        self._log_dispatch_exception(
                            "dispatch_failed_unexpected",
                            dispatch_window,
                            status="failed",
                            error=str(exc),
                        )
                        send_result = {
                            "status": "failed",
                            "error": str(exc),
                            "topic": dispatch_window.topic,
                        }
                        status = "failed"

                    finished_at = datetime.now(timezone.utc)
                    self.store.finish_dispatch(
                        dispatch_key=dispatch_window.dispatch_key,
                        status=status,
                        result=send_result,
                        now_utc=finished_at,
                    )
                    self._log_dispatch_event(
                        logging.INFO if status == "sent" else logging.ERROR,
                        "dispatch_finished",
                        dispatch_window,
                        status=status,
                        result=send_result,
                    )

                    processed.append(
                        {
                            **metadata,
                            "dispatch_key": dispatch_window.dispatch_key,
                            **send_result,
                        }
                    )

        return {
            "status": "ok",
            "checked_at_utc": reference_now.isoformat(),
            "force": force,
            "schedule_ids": schedule_ids or [],
            "timezones": sorted(timezone_filter) if timezone_filter else [],
            "schedule_count": len(schedules),
            "scanned": scanned_dispatch_targets,
            "due": due_count,
            "processed": processed,
        }

    def _dispatch_log_payload(
        self,
        event: str,
        dispatch_window: DispatchWindow,
        **extra_fields: Any,
    ) -> str:
        payload: dict[str, Any] = {
            "event": event,
            "schedule_id": dispatch_window.schedule.schedule_id,
            "schedule_scope": dispatch_window.schedule.target_scope,
            "dispatch_key": dispatch_window.dispatch_key,
            "timezone": dispatch_window.target_timezone_name,
            "timezone_key": dispatch_window.target_timezone_key,
            "topic": dispatch_window.topic,
            "topics": list(dispatch_window.topics),
            "force": dispatch_window.force,
            "scheduled_time_local": dispatch_window.scheduled_for_local.strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "scheduled_time_utc": dispatch_window.scheduled_for_utc.isoformat(),
        }
        payload.update(extra_fields)
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    def _log_dispatch_event(
        self,
        level: int,
        event: str,
        dispatch_window: DispatchWindow,
        **extra_fields: Any,
    ) -> None:
        LOGGER.log(
            level,
            "dispatch_event=%s",
            self._dispatch_log_payload(event, dispatch_window, **extra_fields),
        )

    def _log_dispatch_exception(
        self,
        event: str,
        dispatch_window: DispatchWindow,
        **extra_fields: Any,
    ) -> None:
        LOGGER.exception(
            "dispatch_event=%s",
            self._dispatch_log_payload(event, dispatch_window, **extra_fields),
        )

    def _load_schedules(self) -> list[NotificationSchedule]:
        try:
            document = self.store.load_schedule_document()
        except ScheduleStoreError as exc:
            raise PayloadValidationError(str(exc)) from exc

        raw_schedules = document.get("schedules")
        if not isinstance(raw_schedules, list):
            raise PayloadValidationError("Schedule file must contain an array 'schedules'.")

        root_default_language = str(
            document.get("default_language") or self.default_language
        ).strip().lower() or self.default_language

        schedules: list[NotificationSchedule] = []
        seen_ids: set[str] = set()
        for index, raw_item in enumerate(raw_schedules):
            schedule = self._normalize_schedule(
                raw_item=raw_item,
                index=index,
                root_default_language=root_default_language,
            )
            if schedule.schedule_id in seen_ids:
                raise PayloadValidationError(
                    f"Duplicate schedule id '{schedule.schedule_id}' in schedule file."
                )
            seen_ids.add(schedule.schedule_id)
            if schedule.enabled:
                schedules.append(schedule)
        return schedules

    def _normalize_schedule(
        self,
        raw_item: Any,
        index: int,
        root_default_language: str,
    ) -> NotificationSchedule:
        if not isinstance(raw_item, dict):
            raise PayloadValidationError(f"schedules[{index}] must be a JSON object.")

        schedule_id = str(raw_item.get("id") or "").strip()
        if not schedule_id:
            raise PayloadValidationError(f"schedules[{index}].id is required.")

        enabled = bool(raw_item.get("enabled", True))
        raw_timezone = str(raw_item.get("timezone") or "").strip()

        target_scope = "global"
        timezone_name: str | None = None
        if raw_timezone.lower() not in GLOBAL_TIMEZONE_MARKERS:
            try:
                timezone_name = self.timezone_resolver.canonicalize(raw_timezone)
            except TimezoneResolverError as exc:
                raise PayloadValidationError(
                    f"schedules[{index}].timezone {exc}"
                ) from exc
            target_scope = "timezone"

        when = raw_item.get("when")
        if not isinstance(when, dict):
            raise PayloadValidationError(
                f"schedules[{index}].when must be a JSON object."
            )

        schedule_type = str(when.get("type") or "").strip().lower()
        if schedule_type not in {"daily", "once"}:
            raise PayloadValidationError(
                f"schedules[{index}].when.type must be 'daily' or 'once'."
            )

        daily_times: tuple[time, ...] = ()
        once_local: datetime | None = None
        if schedule_type == "daily":
            daily_times = self._parse_daily_time_values(
                raw_value=when.get("time"),
                field_name=f"schedules[{index}].when.time",
            )
        else:
            once_local = self._parse_local_datetime_value(
                raw_value=when.get("datetime"),
                field_name=f"schedules[{index}].when.datetime",
            )

        default_language = str(
            raw_item.get("default_language") or root_default_language
        ).strip().lower() or root_default_language

        title_map = self._normalize_localized_field(
            raw_value=raw_item.get("title"),
            field_name=f"schedules[{index}].title",
            default_language=default_language,
        )
        des_map = self._normalize_localized_field(
            raw_value=raw_item.get("des", raw_item.get("body")),
            field_name=f"schedules[{index}].des",
            default_language=default_language,
        )
        localized_content = self._merge_localized_content(
            title_map=title_map,
            des_map=des_map,
            default_language=default_language,
            field_prefix=f"schedules[{index}]",
        )

        extra_data = self._normalize_extra_data(
            raw_value=raw_item.get("data"),
            field_name=f"schedules[{index}].data",
        )

        return NotificationSchedule(
            schedule_id=schedule_id,
            enabled=enabled,
            target_scope=target_scope,
            timezone_name=timezone_name,
            schedule_type=schedule_type,
            daily_times=daily_times,
            once_local=once_local,
            default_language=default_language,
            localized_content=localized_content,
            extra_data=extra_data,
        )

    def _filter_schedules(
        self,
        schedules: list[NotificationSchedule],
        schedule_ids: list[str] | None,
    ) -> list[NotificationSchedule]:
        filtered = schedules
        if schedule_ids:
            normalized_schedule_ids = {
                str(item).strip()
                for item in schedule_ids
                if str(item).strip()
            }
            filtered = [
                item for item in filtered if item.schedule_id in normalized_schedule_ids
            ]
            found_ids = {item.schedule_id for item in filtered}
            missing_ids = sorted(normalized_schedule_ids - found_ids)
            if missing_ids:
                raise PayloadValidationError(
                    f"Unknown schedule ids: {', '.join(missing_ids)}."
                )
        return filtered

    def _resolve_schedule_target_timezones(
        self,
        schedule: NotificationSchedule,
        timezone_filter: set[str] | None,
    ) -> list[str]:
        if schedule.target_scope == "timezone":
            assert schedule.timezone_name is not None
            if timezone_filter and schedule.timezone_name not in timezone_filter:
                return []
            return [schedule.timezone_name]

        target_timezones = self.timezone_resolver.list_target_timezones()
        if timezone_filter:
            return [item for item in target_timezones if item in timezone_filter]
        return target_timezones

    def _resolve_dispatch_windows(
        self,
        schedule: NotificationSchedule,
        target_timezone_name: str,
        now_utc: datetime,
        force: bool,
    ) -> list[DispatchWindow]:
        target_timezone_name = self.timezone_resolver.canonicalize(target_timezone_name)
        local_zone = ZoneInfo(target_timezone_name)
        local_now = now_utc.astimezone(local_zone)

        if schedule.schedule_type == "daily":
            assert schedule.daily_times
            candidate_times = schedule.daily_times
            if force:
                candidate_times = (
                    self._select_manual_daily_time(
                        daily_times=schedule.daily_times,
                        local_now=local_now,
                    ),
                )
            dispatch_windows: list[DispatchWindow] = []
            for daily_time in candidate_times:
                scheduled_for_local = datetime.combine(
                    local_now.date(),
                    daily_time,
                    tzinfo=local_zone,
                )
                is_due = scheduled_for_local <= local_now < (
                    scheduled_for_local + timedelta(minutes=1)
                )
                if not force and not is_due:
                    continue
                dispatch_windows.append(
                    self._build_dispatch_window(
                        schedule=schedule,
                        target_timezone_name=target_timezone_name,
                        local_now=local_now,
                        scheduled_for_local=scheduled_for_local,
                        force=force,
                        now_utc=now_utc,
                    )
                )
            return dispatch_windows
        assert schedule.once_local is not None
        scheduled_for_local = schedule.once_local.replace(tzinfo=local_zone)

        is_due = scheduled_for_local <= local_now < scheduled_for_local + timedelta(
            minutes=1
        )
        if not force and not is_due:
            return []

        return [
            self._build_dispatch_window(
                schedule=schedule,
                target_timezone_name=target_timezone_name,
                local_now=local_now,
                scheduled_for_local=scheduled_for_local,
                force=force,
                now_utc=now_utc,
            )
        ]

    def _build_dispatch_window(
        self,
        schedule: NotificationSchedule,
        target_timezone_name: str,
        local_now: datetime,
        scheduled_for_local: datetime,
        force: bool,
        now_utc: datetime,
    ) -> DispatchWindow:
        scheduled_for_utc = scheduled_for_local.astimezone(timezone.utc)
        target_timezone_key = topic_timezone_key(target_timezone_name)
        topic = f"{self.topic_prefix}{target_timezone_key}"
        topics = [topic]
        for equivalent_timezone_name in self.timezone_resolver.equivalent_timezones(
            target_timezone_name
        ):
            equivalent_topic = (
                f"{self.topic_prefix}{topic_timezone_key(equivalent_timezone_name)}"
            )
            if equivalent_topic not in topics:
                topics.append(equivalent_topic)

        for generated_topic in topics:
            if not TOPIC_PATTERN.fullmatch(generated_topic):
                raise PayloadValidationError(
                    f"Generated topic '{generated_topic}' is invalid for FCM."
                )

        if force:
            dispatch_key = (
                f"{schedule.schedule_id}__{target_timezone_key}__manual__"
                f"{now_utc.strftime('%Y%m%dT%H%M%SZ')}"
            )
        else:
            dispatch_key = (
                f"{schedule.schedule_id}__{target_timezone_key}__"
                f"{scheduled_for_utc.strftime('%Y%m%dT%H%M%SZ')}"
            )

        return DispatchWindow(
            schedule=schedule,
            target_timezone_name=target_timezone_name,
            target_timezone_key=target_timezone_key,
            topic=topic,
            topics=tuple(topics),
            local_now=local_now,
            scheduled_for_local=scheduled_for_local,
            scheduled_for_utc=scheduled_for_utc,
            dispatch_key=dispatch_key,
            force=force,
        )

    def _select_manual_daily_time(
        self,
        daily_times: tuple[time, ...],
        local_now: datetime,
    ) -> time:
        return min(
            daily_times,
            key=lambda item: abs(
                (
                    datetime.combine(
                        local_now.date(),
                        item,
                        tzinfo=local_now.tzinfo,
                    )
                    - local_now
                ).total_seconds()
            ),
        )

    def _send_schedule(self, dispatch_window: DispatchWindow) -> dict[str, Any]:
        content_variant_count = localized_content_variant_count(
            dispatch_window.schedule.localized_content,
        )
        content_variant_key = self._content_variant_key(dispatch_window)
        content_variant_index = self.store.claim_content_variant(
            content_key=content_variant_key,
            variant_count=content_variant_count,
            metadata={
                "schedule_id": dispatch_window.schedule.schedule_id,
                "timezone": dispatch_window.target_timezone_name,
                "timezone_key": dispatch_window.target_timezone_key,
                "topic": dispatch_window.topic,
                "scheduled_time_local": dispatch_window.scheduled_for_local.strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
                "scheduled_time_utc": dispatch_window.scheduled_for_utc.isoformat(),
            },
            now_utc=datetime.now(timezone.utc),
        )
        try:
            payload = self._build_fcm_data(
                dispatch_window,
                content_variant_index=content_variant_index,
                content_variant_count=content_variant_count,
                content_variant_key=content_variant_key,
            )
            self._validate_payload_size(payload, dispatch_window.schedule.schedule_id)
        except Exception as exc:
            self.store.finish_content_variant(
                content_key=content_variant_key,
                variant_index=content_variant_index,
                variant_count=content_variant_count,
                status="failed",
                result={"error": str(exc)},
                now_utc=datetime.now(timezone.utc),
            )
            raise
        message_ids: dict[str, str] = {}
        topic_errors: list[dict[str, str]] = []
        self._log_dispatch_event(
            logging.INFO,
            "dispatch_send_started",
            dispatch_window,
            content_variant_index=content_variant_index + 1,
            content_variant_count=content_variant_count,
            content_variant_key=content_variant_key,
            payload_keys=sorted(payload),
        )

        for topic in dispatch_window.topics:
            try:
                message = messaging.Message(
                    data=payload,
                    topic=topic,
                    android=messaging.AndroidConfig(priority="high"),
                )
                message_id = messaging.send(message, app=self.firebase_app)
                message_ids[topic] = message_id
                self._log_dispatch_event(
                    logging.INFO,
                    "dispatch_alias_sent",
                    dispatch_window,
                    alias_topic=topic,
                    content_variant_index=content_variant_index + 1,
                    content_variant_count=content_variant_count,
                    message_id=message_id,
                )
            except (ValueError, exceptions.FirebaseError) as exc:
                self._log_dispatch_exception(
                    "dispatch_alias_failed",
                    dispatch_window,
                    alias_topic=topic,
                    content_variant_index=content_variant_index + 1,
                    error=str(exc),
                )
                topic_errors.append(
                    {
                        "topic": topic,
                        "error": str(exc),
                    }
                )
            except Exception as exc:
                self._log_dispatch_exception(
                    "dispatch_alias_failed_unexpected",
                    dispatch_window,
                    alias_topic=topic,
                    content_variant_index=content_variant_index + 1,
                    error=str(exc),
                )
                topic_errors.append(
                    {
                        "topic": topic,
                        "error": str(exc),
                    }
                )

        if not message_ids:
            self.store.finish_content_variant(
                content_key=content_variant_key,
                variant_index=content_variant_index,
                variant_count=content_variant_count,
                status="failed",
                result={"topic_errors": topic_errors},
                now_utc=datetime.now(timezone.utc),
            )
            raise PayloadValidationError(
                "Unable to send notification to any timezone topic alias."
            )

        primary_message_id = (
            message_ids.get(dispatch_window.topic) or next(iter(message_ids.values()))
        )
        result = {
            "status": "sent",
            "message_id": primary_message_id,
            "message_ids": message_ids,
            "topic": dispatch_window.topic,
            "topics": list(dispatch_window.topics),
            "topic_errors": topic_errors,
            "languages": sorted(dispatch_window.schedule.localized_content),
            "default_language": dispatch_window.schedule.default_language,
            "payload_mode": "data_only_multilingual",
            "content_variant_index": content_variant_index + 1,
            "content_variant_count": content_variant_count,
            "content_variant_key": content_variant_key,
        }
        self.store.finish_content_variant(
            content_key=content_variant_key,
            variant_index=content_variant_index,
            variant_count=content_variant_count,
            status="sent",
            result=result,
            now_utc=datetime.now(timezone.utc),
        )
        return result

    def _content_variant_key(self, dispatch_window: DispatchWindow) -> str:
        return (
            f"{dispatch_window.schedule.schedule_id}__"
            f"{dispatch_window.target_timezone_key}"
        )

    def _build_fcm_data(
        self,
        dispatch_window: DispatchWindow,
        content_variant_index: int,
        content_variant_count: int,
        content_variant_key: str,
    ) -> dict[str, str]:
        schedule = dispatch_window.schedule
        resolved_localized_content = resolve_localized_content(
            schedule.localized_content,
            content_variant_index=content_variant_index,
        )
        localized_content = json.dumps(
            resolved_localized_content,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        default_content = resolved_localized_content[schedule.default_language]
        payload = {
            "id": schedule.schedule_id,
            "schedule_id": schedule.schedule_id,
            "schedule_scope": schedule.target_scope,
            "topic": dispatch_window.topic,
            "timezone": dispatch_window.target_timezone_name,
            "timezone_key": dispatch_window.target_timezone_key,
            "default_language": schedule.default_language,
            "schedule_type": schedule.schedule_type,
            "scheduled_time_local": dispatch_window.scheduled_for_local.strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "scheduled_time_utc": dispatch_window.scheduled_for_utc.isoformat(),
            "content_variant_index": str(content_variant_index + 1),
            "content_variant_count": str(content_variant_count),
            "content_variant_key": content_variant_key,
            "title": default_content["title"],
            "des": default_content["des"],
            "localized_content": localized_content,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }

        for key, value in schedule.extra_data.items():
            payload[key] = value

        return payload

    def _validate_payload_size(
        self,
        payload: dict[str, str],
        schedule_id: str,
    ) -> None:
        total_bytes = sum(
            len(str(key).encode("utf-8")) + len(str(value).encode("utf-8"))
            for key, value in payload.items()
        )
        if total_bytes > SAFE_FCM_DATA_BYTES:
            raise PayloadValidationError(
                f"Schedule '{schedule_id}' is too large for FCM data payload "
                f"({total_bytes} bytes). Reduce languages or message length."
            )

    def _normalize_localized_field(
        self,
        raw_value: Any,
        field_name: str,
        default_language: str,
    ) -> dict[str, tuple[str, ...]]:
        if raw_value is None:
            raise PayloadValidationError(f"Field '{field_name}' is required.")

        if isinstance(raw_value, str):
            cleaned = raw_value.strip()
            if not cleaned:
                raise PayloadValidationError(f"Field '{field_name}' must not be empty.")
            return {default_language: (cleaned,)}

        if not isinstance(raw_value, dict):
            raise PayloadValidationError(
                f"Field '{field_name}' must be a string or an object of language -> text/text[]."
            )

        normalized: dict[str, tuple[str, ...]] = {}
        for raw_language, raw_text in raw_value.items():
            language = str(raw_language).strip().lower()
            if not language:
                continue
            normalized_variants = self._normalize_text_variants(
                raw_value=raw_text,
                field_name=f"{field_name}.{language}",
            )
            if not normalized_variants:
                continue
            normalized[language] = normalized_variants

        if not normalized:
            raise PayloadValidationError(f"Field '{field_name}' must not be empty.")

        return normalized

    def _merge_localized_content(
        self,
        title_map: dict[str, tuple[str, ...]],
        des_map: dict[str, tuple[str, ...]],
        default_language: str,
        field_prefix: str,
    ) -> dict[str, dict[str, tuple[str, ...]]]:
        if default_language not in title_map:
            title_fallback = next(iter(title_map.values()), ())
            if title_fallback:
                title_map[default_language] = title_fallback

        if default_language not in des_map:
            des_fallback = next(iter(des_map.values()), ())
            if des_fallback:
                des_map[default_language] = des_fallback

        if default_language not in title_map or default_language not in des_map:
            raise PayloadValidationError(
                f"{field_prefix} must include title/des for default language '{default_language}'."
            )

        missing_title_languages = sorted(set(REQUIRED_LANGUAGE_CODES) - set(title_map))
        missing_des_languages = sorted(set(REQUIRED_LANGUAGE_CODES) - set(des_map))
        if missing_title_languages or missing_des_languages:
            missing_parts = []
            if missing_title_languages:
                missing_parts.append(
                    f"title missing: {', '.join(missing_title_languages)}"
                )
            if missing_des_languages:
                missing_parts.append(f"des missing: {', '.join(missing_des_languages)}")
            raise PayloadValidationError(
                f"{field_prefix} must include all required languages "
                f"({', '.join(REQUIRED_LANGUAGE_CODES)}); {'; '.join(missing_parts)}."
            )

        languages = set(title_map) | set(des_map) | set(REQUIRED_LANGUAGE_CODES)
        localized_content: dict[str, dict[str, tuple[str, ...]]] = {}
        for language in sorted(languages):
            title = title_map.get(language) or title_map.get(default_language)
            des = des_map.get(language) or des_map.get(default_language)
            if not title or not des:
                raise PayloadValidationError(
                    f"{field_prefix} is missing title/des for language '{language}'."
                )
            localized_content[language] = {
                "title": title,
                "des": des,
            }

        return localized_content

    def _normalize_text_variants(
        self,
        raw_value: Any,
        field_name: str,
    ) -> tuple[str, ...]:
        if isinstance(raw_value, str):
            cleaned = raw_value.strip()
            if not cleaned:
                raise PayloadValidationError(f"Field '{field_name}' must not be empty.")
            return (cleaned,)

        if not isinstance(raw_value, list):
            raise PayloadValidationError(
                f"Field '{field_name}' must be a string or an array of strings."
            )

        normalized_variants: list[str] = []
        for index, item in enumerate(raw_value):
            cleaned = str(item).strip()
            if not cleaned:
                raise PayloadValidationError(
                    f"Field '{field_name}[{index}]' must not be empty."
                )
            normalized_variants.append(cleaned)

        if not normalized_variants:
            raise PayloadValidationError(f"Field '{field_name}' must not be empty.")

        if len(normalized_variants) > MAX_LOCALIZED_VARIANTS:
            raise PayloadValidationError(
                f"Field '{field_name}' supports at most {MAX_LOCALIZED_VARIANTS} variants."
            )

        return tuple(normalized_variants)

    def _normalize_extra_data(
        self,
        raw_value: Any,
        field_name: str,
    ) -> dict[str, str]:
        if raw_value is None:
            return {}
        if not isinstance(raw_value, dict):
            raise PayloadValidationError(f"Field '{field_name}' must be a JSON object.")

        normalized: dict[str, str] = {}
        for raw_key, raw_item in raw_value.items():
            key = str(raw_key).strip()
            if not key:
                continue
            if isinstance(raw_item, str):
                normalized[key] = raw_item
            else:
                normalized[key] = json.dumps(raw_item, ensure_ascii=False)
        return normalized

    def _parse_time_value(self, raw_value: Any, field_name: str) -> time:
        if raw_value is None:
            raise PayloadValidationError(f"Field '{field_name}' is required.")

        raw_text = str(raw_value).strip()
        for pattern in TIME_ONLY_PATTERNS:
            try:
                return datetime.strptime(raw_text, pattern).time()
            except ValueError:
                continue

        raise PayloadValidationError(
            f"Field '{field_name}' must match HH:MM or HH:MM:SS."
        )

    def _parse_daily_time_values(
        self,
        raw_value: Any,
        field_name: str,
    ) -> tuple[time, ...]:
        if raw_value is None:
            raise PayloadValidationError(f"Field '{field_name}' is required.")

        raw_items: list[Any]
        if isinstance(raw_value, list):
            raw_items = raw_value
        else:
            raw_items = str(raw_value).split(",")

        parsed_items: list[time] = []
        for index, raw_item in enumerate(raw_items):
            cleaned = str(raw_item).strip()
            if not cleaned:
                continue
            parsed_items.append(
                self._parse_time_value(
                    raw_value=cleaned,
                    field_name=f"{field_name}[{index}]",
                )
            )

        if not parsed_items:
            raise PayloadValidationError(
                f"Field '{field_name}' must include at least one time value."
            )

        deduplicated = sorted(
            {(item.hour, item.minute, item.second): item for item in parsed_items}.values(),
            key=lambda item: (item.hour, item.minute, item.second),
        )
        return tuple(deduplicated)

    def _parse_local_datetime_value(
        self,
        raw_value: Any,
        field_name: str,
    ) -> datetime:
        if raw_value is None:
            raise PayloadValidationError(f"Field '{field_name}' is required.")

        raw_text = str(raw_value).strip()
        try:
            parsed = datetime.fromisoformat(raw_text)
            if parsed.tzinfo is not None:
                return parsed.replace(tzinfo=None)
        except ValueError:
            pass

        for pattern in DATETIME_PATTERNS:
            try:
                return datetime.strptime(raw_text, pattern)
            except ValueError:
                continue

        raise PayloadValidationError(
            f"Field '{field_name}' must be a local datetime string."
        )

    def _normalize_limit(self, limit: int) -> int:
        normalized_limit = int(limit)
        if normalized_limit < 1:
            raise PayloadValidationError("Query parameter 'limit' must be at least 1.")
        return min(normalized_limit, 500)

    def _normalize_timezones(self, timezones: list[str]) -> set[str]:
        normalized: set[str] = set()
        for item in timezones:
            timezone_name = str(item).strip()
            if not timezone_name:
                continue
            try:
                normalized.add(self.timezone_resolver.canonicalize(timezone_name))
            except TimezoneResolverError as exc:
                raise PayloadValidationError(str(exc)) from exc
        return normalized


def topic_timezone_key(timezone_name: str) -> str:
    normalized = TIMEZONE_TOPIC_SEGMENT_PATTERN.sub(
        "_",
        timezone_name.strip().lower(),
    ).strip("_")
    if not normalized:
        raise PayloadValidationError(
            f"Timezone '{timezone_name}' cannot be converted into a topic suffix."
        )
    return normalized


def format_time_value(value: time) -> str:
    if value.second == 0:
        return value.strftime("%H:%M")
    return value.strftime("%H:%M:%S")


def serialize_localized_content(
    localized_content: dict[str, dict[str, tuple[str, ...]]],
) -> dict[str, dict[str, str | list[str]]]:
    serialized: dict[str, dict[str, str | list[str]]] = {}
    for language, content in localized_content.items():
        serialized[language] = {
            "title": serialize_text_variants(content["title"]),
            "des": serialize_text_variants(content["des"]),
        }
    return serialized


def serialize_text_variants(value: tuple[str, ...]) -> str | list[str]:
    if len(value) == 1:
        return value[0]
    return list(value)


def resolve_localized_content(
    localized_content: dict[str, dict[str, tuple[str, ...]]],
    content_variant_index: int,
) -> dict[str, dict[str, str]]:
    resolved: dict[str, dict[str, str]] = {}
    for language, content in localized_content.items():
        title_options = content["title"]
        des_options = content["des"]
        resolved[language] = {
            "title": title_options[content_variant_index % len(title_options)],
            "des": des_options[content_variant_index % len(des_options)],
        }
    return resolved


def localized_content_variant_count(
    localized_content: dict[str, dict[str, tuple[str, ...]]],
) -> int:
    return max(
        max(len(content["title"]), len(content["des"]))
        for content in localized_content.values()
    )
