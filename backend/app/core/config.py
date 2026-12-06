"""Settings, read from environment variables with local-demo defaults."""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

# SQLite file built by database/seeds/seed_demo.py.
DB_PATH = Path(os.environ.get("MEDAID_DB", REPO_ROOT / "database" / "output" / "medaid.db"))

# The built website (npm run build). Served by FastAPI only if the folder exists.
FRONTEND_DIST = Path(os.environ.get("MEDAID_FRONTEND_DIST", REPO_ROOT / "frontend" / "dist"))

SESSION_COOKIE ="medaid_session"
SESSION_DAYS = 7
# Local dev runs over plain HTTP, so Secure is off unless set (see docs/api-conventions.md).
COOKIE_SECURE = os.environ.get("MEDAID_COOKIE_SECURE", "false").lower() == "true"

# Login throttling: this many failures per email within the window returns 429.
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 300

# The engine needs at least this many readings at different dates.
MIN_POINTS = 3
