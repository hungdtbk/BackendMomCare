import json
import threading
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class ScheduleStoreError(ValueError):
    pass


class JsonScheduleStore:
    def __init__(
        self,
        schedules_file_path: str,
        state_file_path: str,
        max_dispatch_records: int = 500,
    ) -> None:
        self.schedules_path = Path(schedules_file_path).resolve()
        self.state_path = Path(state_file_path).resolve()
        self.max_dispatch_records = max_dispatch_records
        self._lock = threading.Lock()

    def load_schedule_document(self) -> dict[str, Any]:
        if not self.schedules_path.is_file():
            raise ScheduleStoreError(
                f"Schedule file '{self.schedules_path}' was not found."
            )

        try:
            payload = json.loads(self.schedules_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ScheduleStoreError(
                f"Schedule file '{self.schedules_path}' is not valid JSON."
            ) from exc

        if not isinstance(payload, dict):
            raise ScheduleStoreError("Schedule file root must be a JSON object.")

        return payload

    def list_dispatches(self) -> list[dict[str, Any]]:
        with self._lock:
            state = self._load_state_unlocked()
            dispatches = state.get("dispatches", [])
            if not isinstance(dispatches, list):
                return []
            return [deepcopy(item) for item in dispatches if isinstance(item, dict)]

    def claim_dispatch(
        self,
        dispatch_key: str,
        metadata: dict[str, Any],
        now_utc: datetime,
        stale_after: timedelta = timedelta(minutes=15),
    ) -> bool:
        with self._lock:
            state = self._load_state_unlocked()
            dispatches = self._normalize_dispatches(state)
            existing = next(
                (
                    item
                    for item in dispatches
                    if str(item.get("dispatch_key") or "") == dispatch_key
                ),
                None,
            )
            if existing is not None:
                status = str(existing.get("status") or "").lower()
                if status == "sent":
                    return False
                if status == "processing":
                    claimed_at = self._parse_utc_datetime(existing.get("claimed_at_utc"))
                    if claimed_at and claimed_at >= now_utc - stale_after:
                        return False

            record = {
                **metadata,
                "dispatch_key": dispatch_key,
                "status": "processing",
                "claimed_at_utc": now_utc.isoformat(),
                "sent_at_utc": None,
                "updated_at_utc": now_utc.isoformat(),
            }
            dispatches = [
                item
                for item in dispatches
                if str(item.get("dispatch_key") or "") != dispatch_key
            ]
            dispatches.append(record)
            state["dispatches"] = self._trim_dispatches(dispatches)
            self._write_state_unlocked(state)
            return True

    def finish_dispatch(
        self,
        dispatch_key: str,
        status: str,
        result: dict[str, Any],
        now_utc: datetime,
    ) -> None:
        with self._lock:
            state = self._load_state_unlocked()
            dispatches = self._normalize_dispatches(state)
            updated = False
            for item in dispatches:
                if str(item.get("dispatch_key") or "") != dispatch_key:
                    continue
                item["status"] = status
                item["result"] = deepcopy(result)
                item["sent_at_utc"] = now_utc.isoformat()
                item["updated_at_utc"] = now_utc.isoformat()
                updated = True
                break

            if not updated:
                dispatches.append(
                    {
                        "dispatch_key": dispatch_key,
                        "status": status,
                        "result": deepcopy(result),
                        "claimed_at_utc": None,
                        "sent_at_utc": now_utc.isoformat(),
                        "updated_at_utc": now_utc.isoformat(),
                    }
                )

            state["dispatches"] = self._trim_dispatches(dispatches)
            self._write_state_unlocked(state)

    def claim_content_variant(
        self,
        content_key: str,
        variant_count: int,
        metadata: dict[str, Any],
        now_utc: datetime,
        stale_after: timedelta = timedelta(minutes=15),
    ) -> int:
        if variant_count <= 1:
            return 0

        normalized_content_key = str(content_key).strip()
        if not normalized_content_key:
            raise ScheduleStoreError("Content key must not be empty.")

        with self._lock:
            state = self._load_state_unlocked()
            content_variants = self._normalize_content_variants(state)
            entry = content_variants.get(normalized_content_key, {})
            cycle = self._coerce_int(entry.get("cycle"), default=0)
            sent_indices = self._normalize_variant_indices(
                entry.get("sent_indices"),
                variant_count,
            )
            processing = self._normalize_processing_variants(
                entry.get("processing"),
                variant_count,
                now_utc,
                stale_after,
            )

            if len(sent_indices) >= variant_count:
                cycle += 1
                sent_indices = []
                processing = []

            unavailable_indices = {
                *sent_indices,
                *(item["index"] for item in processing),
            }
            available_indices = [
                index
                for index in range(variant_count)
                if index not in unavailable_indices
            ]
            if not available_indices:
                cycle += 1
                sent_indices = []
                processing = []
                available_indices = list(range(variant_count))

            variant_index = available_indices[0]
            processing.append(
                {
                    "index": variant_index,
                    "claimed_at_utc": now_utc.isoformat(),
                    "metadata": deepcopy(metadata),
                }
            )

            content_variants[normalized_content_key] = {
                "variant_count": variant_count,
                "cycle": cycle,
                "sent_indices": sent_indices,
                "processing": processing,
                "updated_at_utc": now_utc.isoformat(),
            }
            state["content_variants"] = content_variants
            self._write_state_unlocked(state)
            return variant_index

    def finish_content_variant(
        self,
        content_key: str,
        variant_index: int,
        variant_count: int,
        status: str,
        result: dict[str, Any],
        now_utc: datetime,
    ) -> None:
        if variant_count <= 1:
            return

        normalized_content_key = str(content_key).strip()
        if not normalized_content_key:
            return

        with self._lock:
            state = self._load_state_unlocked()
            content_variants = self._normalize_content_variants(state)
            entry = content_variants.get(normalized_content_key, {})
            sent_indices = self._normalize_variant_indices(
                entry.get("sent_indices"),
                variant_count,
            )
            processing = [
                item
                for item in self._normalize_processing_variants(
                    entry.get("processing"),
                    variant_count,
                    now_utc,
                    stale_after=timedelta(minutes=15),
                )
                if item["index"] != variant_index
            ]

            normalized_status = str(status).strip().lower()
            if normalized_status == "sent" and variant_index not in sent_indices:
                sent_indices.append(variant_index)

            content_variants[normalized_content_key] = {
                "variant_count": variant_count,
                "cycle": self._coerce_int(entry.get("cycle"), default=0),
                "sent_indices": sent_indices[-variant_count:],
                "processing": processing,
                "last_variant_index": variant_index,
                "last_status": normalized_status,
                "last_result": deepcopy(result),
                "updated_at_utc": now_utc.isoformat(),
            }
            state["content_variants"] = content_variants
            self._write_state_unlocked(state)

    def clear_dispatch_state(self) -> int:
        with self._lock:
            dispatches = self._load_state_unlocked().get("dispatches", [])
            deleted_count = len(dispatches) if isinstance(dispatches, list) else 0
            self._write_state_unlocked({"dispatches": [], "content_variants": {}})
            return deleted_count

    def delete_dispatch(self, dispatch_key: str) -> dict[str, Any] | None:
        with self._lock:
            state = self._load_state_unlocked()
            dispatches = self._normalize_dispatches(state)
            remaining: list[dict[str, Any]] = []
            deleted: dict[str, Any] | None = None
            for item in dispatches:
                if str(item.get("dispatch_key") or "") == dispatch_key:
                    deleted = deepcopy(item)
                    continue
                remaining.append(item)

            if deleted is None:
                return None

            state["dispatches"] = remaining
            self._write_state_unlocked(state)
            return deleted

    def _load_state_unlocked(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {"dispatches": []}

        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"dispatches": []}

        if not isinstance(payload, dict):
            return {"dispatches": []}
        return payload

    def _write_state_unlocked(self, payload: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.state_path.with_suffix(f"{self.state_path.suffix}.tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp_path.replace(self.state_path)

    def _normalize_dispatches(self, state: dict[str, Any]) -> list[dict[str, Any]]:
        dispatches = state.get("dispatches", [])
        if not isinstance(dispatches, list):
            return []
        return [deepcopy(item) for item in dispatches if isinstance(item, dict)]

    def _normalize_content_variants(
        self,
        state: dict[str, Any],
    ) -> dict[str, dict[str, Any]]:
        content_variants = state.get("content_variants", {})
        if not isinstance(content_variants, dict):
            return {}
        return {
            str(key): deepcopy(value)
            for key, value in content_variants.items()
            if str(key).strip() and isinstance(value, dict)
        }

    def _normalize_variant_indices(
        self,
        raw_value: Any,
        variant_count: int,
    ) -> list[int]:
        if not isinstance(raw_value, list):
            return []

        normalized: list[int] = []
        for item in raw_value:
            index = self._coerce_int(item, default=-1)
            if 0 <= index < variant_count and index not in normalized:
                normalized.append(index)
        return normalized

    def _normalize_processing_variants(
        self,
        raw_value: Any,
        variant_count: int,
        now_utc: datetime,
        stale_after: timedelta,
    ) -> list[dict[str, Any]]:
        if not isinstance(raw_value, list):
            return []

        normalized: list[dict[str, Any]] = []
        for item in raw_value:
            if not isinstance(item, dict):
                continue

            index = self._coerce_int(item.get("index"), default=-1)
            if not 0 <= index < variant_count:
                continue

            claimed_at = self._parse_utc_datetime(item.get("claimed_at_utc"))
            if claimed_at and claimed_at < now_utc - stale_after:
                continue

            normalized.append(
                {
                    "index": index,
                    "claimed_at_utc": (
                        claimed_at.isoformat()
                        if claimed_at
                        else now_utc.isoformat()
                    ),
                    "metadata": deepcopy(item.get("metadata") or {}),
                }
            )
        return normalized

    def _trim_dispatches(self, dispatches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        dispatches.sort(
            key=lambda item: str(item.get("updated_at_utc") or ""),
            reverse=True,
        )
        return dispatches[: self.max_dispatch_records]

    def _coerce_int(self, raw_value: Any, default: int) -> int:
        try:
            return int(raw_value)
        except (TypeError, ValueError):
            return default

    def _parse_utc_datetime(self, raw_value: Any) -> datetime | None:
        if not raw_value:
            return None

        try:
            parsed = datetime.fromisoformat(str(raw_value).replace("Z", "+00:00"))
        except ValueError:
            return None

        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
