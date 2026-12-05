import sqlite3
import uuid

from ..core.deps import utc_now


def record(db: sqlite3.Connection, patient_id: str, resource: str, actor: str = "You (web portal)"):
    db.execute(
        "INSERT INTO access_log VALUES (?,?,?,?,?)",
        (str(uuid.uuid4()), patient_id, utc_now(), actor, resource),
    )
