import json
from pathlib import Path

STORE_PATH = Path(__file__).resolve().parent.parent / "processed_emails.json"


def load_processed() -> set[str]:
    try:
        return set(json.loads(STORE_PATH.read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError, TypeError):
        return set()  # missing or damaged file: treat as "nothing processed yet"


def mark_processed(message_ids) -> None:
    ids = load_processed() | set(message_ids)
    STORE_PATH.write_text(json.dumps(sorted(ids)), encoding="utf-8")