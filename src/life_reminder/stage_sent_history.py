"""Reconcile sent keys from DaLife without changing either bot's active state."""

import argparse
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3

from life_reminder.state import SentStore


def reconcile(db, existing):
    merged = set(existing)
    unmapped = 0
    for event_key, status, payload_json in db.execute(
        "SELECT event_key, status, response_payload_json FROM reminder_events"
    ):
        payload = json.loads(payload_json)
        key = payload.get("legacy_sent_key")
        if not key and status == "sent":
            namespace, _, candidate = event_key.partition(":")
            reminder, _, timestamp = candidate.partition(":")
            if namespace in {"life", "honsanam"} and reminder not in {"", "confirmation"}:
                try:
                    scheduled_at = datetime.fromisoformat(timestamp)
                except ValueError:
                    pass
                else:
                    if scheduled_at.tzinfo is not None:
                        key = candidate
        if key:
            merged.add(key)
        elif status == "sent":
            unmapped += 1
    return merged, unmapped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--existing", type=Path, default=Path(".local/state/sent.json"))
    parser.add_argument("--stage", type=Path, help="Write to a new file only")
    args = parser.parse_args()
    existing = SentStore(args.existing).load()
    with closing(sqlite3.connect(args.source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        merged, unmapped = reconcile(db, existing)
    if args.stage:
        with args.stage.open("x", encoding="utf-8") as output:
            json.dump({"sent": sorted(merged)}, output, indent=2)
            output.write("\n")
    print(json.dumps({"existing": len(existing), "additional": len(merged - existing), "unmapped_sent": unmapped}))


if __name__ == "__main__":
    main()
