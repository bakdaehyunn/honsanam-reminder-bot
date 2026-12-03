import json
import sqlite3
from contextlib import closing

from life_reminder.stage_sent_history import reconcile


def test_reconcile_native_and_imported_delivery_keys_without_confirmations():
    timestamp = "2026-11-26T20:00:00+09:00"
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE reminder_events (event_key, status, response_payload_json)")
        db.executemany("INSERT INTO reminder_events VALUES (?, ?, ?)", [
            (f"life:trash:{timestamp}", "sent", "{}"),
            (f"honsanam:cleaning:{timestamp}", "sent", "{}"),
            (f"honsanam:confirmation:{timestamp}", "sent", "{}"),
            (f"life:nails:{timestamp}", "pending", "{}"),
            ("historical", "sent", json.dumps({"legacy_sent_key": "original"})),
        ])
        merged, unmapped = reconcile(db, {"existing", f"life-not-a-prefix:{timestamp}"})
        assert merged == {
            "existing", f"life-not-a-prefix:{timestamp}", "original",
            f"trash:{timestamp}", f"cleaning:{timestamp}",
        }
        assert unmapped == 1
        assert reconcile(db, merged) == (merged, 1)
