import uuid
from datetime import datetime, timedelta, timezone

from ..core.db import Database
from ..core.deps import utc_now


def record(db: Database, patient_id: str, resource: str, actor: str = "You (web portal)",
           dedupe_seconds: int = 0):
    """Log a read of patient data. With dedupe_seconds, a repeat of the same read within that
    many seconds is not logged again, so a page that polls doesn't flood the log."""
    if dedupe_seconds:
        since = (datetime.now(timezone.utc) - timedelta(seconds=dedupe_seconds)
                 ).strftime("%Y-%m-%dT%H:%M:%SZ")
        recent = db.execute(
            """SELECT 1 FROM access_log WHERE patient_id = ? AND actor = ? AND resource = ?
               AND accessed_at >= ? LIMIT 1""",
            (patient_id, actor, resource, since),
        ).fetchone()
        if recent:
            return
    db.execute(
        "INSERT INTO access_log (id, patient_id, accessed_at, actor, resource) VALUES (?,?,?,?,?)",
        (str(uuid.uuid4()), patient_id, utc_now(), actor, resource),
    )
