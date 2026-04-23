#!/usr/bin/env python3
import json
import sys
from pathlib import Path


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
MAX_LOCALIZED_VARIANTS = 10


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    schedules_path = repo_root / "schedules.json"
    errors: list[str] = []

    try:
        payload = json.loads(schedules_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"ERROR: {schedules_path} was not found.", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"ERROR: schedules.json is not valid JSON: {exc}", file=sys.stderr)
        return 1

    schedules = payload.get("schedules") if isinstance(payload, dict) else None
    if not isinstance(schedules, list):
        print("ERROR: schedules.json must contain a 'schedules' array.", file=sys.stderr)
        return 1

    for index, schedule in enumerate(schedules):
        if not isinstance(schedule, dict):
            errors.append(f"schedules[{index}] must be an object.")
            continue

        schedule_id = str(schedule.get("id") or f"#{index}")
        for field_name in ("title", "des"):
            validate_localized_field(
                raw_value=schedule.get(field_name),
                field_path=f"schedules[{index}] ({schedule_id}).{field_name}",
                errors=errors,
            )

    if errors:
        print("ERROR: schedules.json validation failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print(
        "schedules.json validation OK: "
        f"{len(schedules)} schedule(s), "
        f"{len(REQUIRED_LANGUAGE_CODES)} required languages enforced."
    )
    return 0


def validate_localized_field(
    raw_value: object,
    field_path: str,
    errors: list[str],
) -> None:
    if not isinstance(raw_value, dict):
        errors.append(
            f"{field_path} must be an object with all required language keys."
        )
        return

    language_keys = {str(key).strip().lower() for key in raw_value}
    missing_languages = sorted(set(REQUIRED_LANGUAGE_CODES) - language_keys)
    if missing_languages:
        errors.append(f"{field_path} missing languages: {', '.join(missing_languages)}.")

    for language in REQUIRED_LANGUAGE_CODES:
        if language not in raw_value:
            continue
        validate_text_variants(
            raw_value=raw_value[language],
            field_path=f"{field_path}.{language}",
            errors=errors,
        )


def validate_text_variants(
    raw_value: object,
    field_path: str,
    errors: list[str],
) -> None:
    if isinstance(raw_value, str):
        if not raw_value.strip():
            errors.append(f"{field_path} must not be empty.")
        return

    if not isinstance(raw_value, list):
        errors.append(f"{field_path} must be a string or an array of strings.")
        return

    if not raw_value:
        errors.append(f"{field_path} must include at least 1 variant.")
        return

    if len(raw_value) > MAX_LOCALIZED_VARIANTS:
        errors.append(
            f"{field_path} supports at most {MAX_LOCALIZED_VARIANTS} variants."
        )

    for index, item in enumerate(raw_value):
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{field_path}[{index}] must be a non-empty string.")


if __name__ == "__main__":
    raise SystemExit(main())
