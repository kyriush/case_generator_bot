import json
from pathlib import Path

from modules.database import import_legacy_case, import_legacy_user_settings, init_storage


LEGACY_FILE = Path("data/cases.json")


def main() -> None:
    if not LEGACY_FILE.exists():
        print("data/cases.json not found. Nothing to migrate.")
        return

    init_storage()
    data = json.loads(LEGACY_FILE.read_text(encoding="utf-8"))

    migrated_cases = 0
    for record in data.get("cases", []):
        import_legacy_case(record)
        migrated_cases += 1

    migrated_settings = 0
    for user_id, settings in data.get("user_settings", {}).items():
        import_legacy_user_settings(int(user_id), settings)
        migrated_settings += 1

    print(f"Migration finished: {migrated_cases} cases, {migrated_settings} user settings.")


if __name__ == "__main__":
    main()
