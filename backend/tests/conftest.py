"""Shared fixtures: every test module gets its own freshly seeded copy of the demo database
(SQLite, or PostgreSQL when MEDAID_TEST_DATABASE_URL is set)."""

import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.core import config

SEED = Path(__file__).resolve().parents[2] / "database" / "seeds" / "seed_demo.py"
PASSWORD = "demo1234"


@pytest.fixture(scope="module")
def seed():
    spec = importlib.util.spec_from_file_location("seed_demo", SEED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def postgres_url():
    base_url = os.getenv("MEDAID_TEST_DATABASE_URL")
    if not base_url:
        yield None
        return
    schema = f"medaid_test_{uuid4().hex}"
    with psycopg.connect(base_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield make_conninfo(base_url, options=f"-c search_path={schema}")
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture(scope="module")
def app(tmp_path_factory, seed, postgres_url):
    # A tiny stand-in for the built website, so the route that serves it is tested.
    dist = tmp_path_factory.mktemp("dist")
    (dist / "index.html").write_text("<html>MedAid app</html>")
    (dist / "assets").mkdir()
    (dist / "assets" / "app.js").write_text("console.log('app')")
    with pytest.MonkeyPatch.context() as settings:
        settings.setattr(config, "DATABASE_URL", postgres_url)
        settings.setattr(config, "FRONTEND_DIST", dist)
        if postgres_url:
            seed.seed_postgres(postgres_url)
        else:
            db = tmp_path_factory.mktemp("db") / "medaid.db"
            seed.build(db)
            settings.setattr(config, "DB_PATH", db)
        from app.main import app as fastapi_app
        yield fastapi_app


def login(app, email):
    client = TestClient(app)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return client
