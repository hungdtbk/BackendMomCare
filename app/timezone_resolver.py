import json
from hashlib import sha1
from functools import lru_cache
from pathlib import Path
from zoneinfo import TZPATH, ZoneInfo, ZoneInfoNotFoundError, available_timezones


class TimezoneResolverError(ValueError):
    pass


class CanonicalTimezoneResolver:
    def list_target_timezones(self) -> list[str]:
        bundled = sorted(self._load_bundled_canonical_names())
        if bundled:
            return bundled

        groups = self._group_timezones()
        canonical_zones = [
            self._choose_representative(group)
            for group in groups.values()
            if group
        ]
        return sorted(set(canonical_zones))

    def canonicalize(self, timezone_name: str) -> str:
        group = self._resolve_group(timezone_name)
        return self._choose_representative(group)

    def equivalent_timezones(self, timezone_name: str) -> list[str]:
        return sorted(set(self._resolve_group(timezone_name)))

    @lru_cache(maxsize=1)
    def _group_timezones(self) -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = {}
        for timezone_name in sorted(available_timezones()):
            fingerprint = self._timezone_fingerprint(timezone_name)
            grouped.setdefault(fingerprint, []).append(timezone_name)
        return grouped

    def _choose_representative(self, group: list[str]) -> str:
        preferred_names = self._preferred_names()
        for timezone_name in group:
            if timezone_name in preferred_names:
                return timezone_name
        return sorted(group)[0]

    def _resolve_group(self, timezone_name: str) -> list[str]:
        cleaned = str(timezone_name).strip()
        if not cleaned:
            raise TimezoneResolverError("Timezone must not be empty.")

        try:
            ZoneInfo(cleaned)
        except ZoneInfoNotFoundError as exc:
            raise TimezoneResolverError(
                f"Timezone '{timezone_name}' is not a valid IANA timezone."
            ) from exc

        fingerprint = self._timezone_fingerprint(cleaned)
        return self._group_timezones().get(fingerprint, [cleaned])

    @lru_cache(maxsize=1)
    def _preferred_names(self) -> set[str]:
        preferred = set(self._load_bundled_canonical_names())
        if preferred:
            return preferred

        preferred = set(self._load_zone1970_names())
        preferred.add("UTC")
        return preferred

    @lru_cache(maxsize=1)
    def _load_bundled_canonical_names(self) -> set[str]:
        candidate = Path(__file__).resolve().parent / "canonical_timezones.json"
        if not candidate.exists():
            return set()

        payload = json.loads(candidate.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            return set()
        return {
            str(item).strip()
            for item in payload
            if str(item).strip()
        }

    def _timezone_fingerprint(self, timezone_name: str) -> str:
        zoneinfo_file = self._find_zoneinfo_file(timezone_name)
        if zoneinfo_file is None:
            return timezone_name
        return sha1(zoneinfo_file.read_bytes()).hexdigest()

    def _find_zoneinfo_file(self, timezone_name: str) -> Path | None:
        relative_path = Path(*timezone_name.split("/"))
        for root in TZPATH:
            root_path = Path(root)
            candidate = root_path / relative_path
            if candidate.exists():
                return candidate
        return None

    def _load_zone1970_names(self) -> set[str]:
        for root in TZPATH:
            for filename in ("zone1970.tab", "zone.tab"):
                candidate = Path(root) / filename
                if not candidate.exists():
                    continue

                names: set[str] = set()
                for line in candidate.read_text(encoding="utf-8").splitlines():
                    if not line or line.startswith("#"):
                        continue
                    columns = line.split("\t")
                    if len(columns) >= 3:
                        names.add(columns[2].strip())
                if names:
                    return names
        return set()
