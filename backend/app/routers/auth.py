import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, Response

from ..core import config
from ..core.db import Database, get_db
from ..core.deps import utc_now
from ..core.errors import ApiError
from ..core.security import DUMMY_HASH, hash_password, hash_token, new_session_token, verify_password
from ..schemas.models import Credentials, Profile
from .me import load_profile

router = APIRouter(prefix="/auth", tags=["auth"])

# email -> timestamps of recent failed logins. In memory: fine for one demo server.
_failures: dict[str, list[float]] = defaultdict(list)


def _start_session(db: Database, response: Response, user_id: str) -> None:
    token = new_session_token()
    expires = datetime.now(timezone.utc) + timedelta(days=config.SESSION_DAYS)
    db.execute("INSERT INTO sessions VALUES (?,?,?)",
               (hash_token(token), user_id, expires.strftime("%Y-%m-%dT%H:%M:%SZ")))
    response.set_cookie(
        config.SESSION_COOKIE, token, max_age=config.SESSION_DAYS * 86400,
        httponly=True, samesite="lax", secure=config.COOKIE_SECURE, path="/",
    )


@router.post("/register", status_code=201, response_model=Profile)
def register(body: Credentials, response: Response, db: Database = Depends(get_db)):
    email = body.email.lower()
    password_hash = hash_password(body.password)
    # Serialize assignments so simultaneous signups cannot claim the same patient.
    if db.is_postgres:
        db.execute("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE")
    else:
        db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ApiError(409, "email_taken", "An account with this email already exists.")
    patient = db.execute(
        """SELECT id FROM patients WHERE id NOT IN (SELECT patient_id FROM users)
           ORDER BY last_name LIMIT 1"""
    ).fetchone()
    if patient is None:
        raise ApiError(409, "no_unclaimed_patients",
                       "All demo patients are taken. Reset the database to free them.")
    user_id = str(uuid.uuid4())
    db.execute("INSERT INTO users VALUES (?,?,?,?,?)",
               (user_id, email, password_hash, patient["id"], utc_now()))
    _start_session(db, response, user_id)
    return load_profile(db, patient["id"], email)


@router.post("/login", response_model=Profile)
def login(body: Credentials, response: Response, db: Database = Depends(get_db)):
    email = body.email.lower()
    now = time.time()
    recent = [t for t in _failures[email] if now - t < config.LOGIN_WINDOW_SECONDS]
    _failures[email] = recent
    if len(recent) >= config.LOGIN_MAX_FAILURES:
        raise ApiError(429, "too_many_attempts", "Too many attempts. Try again in a few minutes.")

    user = db.execute("SELECT id, password_hash, patient_id FROM users WHERE email = ?",
                      (email,)).fetchone()
    ok = verify_password(body.password, user["password_hash"] if user else DUMMY_HASH)
    if not user or not ok:
        _failures[email].append(now)
        # Same message for an unknown email and a wrong password.
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")
    _failures.pop(email, None)
    _start_session(db, response, user["id"])
    return load_profile(db, user["patient_id"], email)


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    db: Database = Depends(get_db),
    session: str | None = Cookie(default=None, alias=config.SESSION_COOKIE),
):
    if session:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(session),))
    response.delete_cookie(config.SESSION_COOKIE, path="/")
    response.status_code = 204
    return response
