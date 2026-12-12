"""MedAid API. Run from backend/:

    uvicorn app.main:app --reload

Live API docs: http://localhost:8000/docs
"""

import logging

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse

from .core import config, errors
from .routers import auth, fitness, live, me, providers

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="MedAid API",
    version="0.1.0",
    description="Synthetic data only. Analytics are educational, not medical advice.",
)
errors.install(app)

api = APIRouter(prefix="/api/v1")


@api.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


api.include_router(auth.router)
api.include_router(me.router)
api.include_router(live.router)
api.include_router(fitness.router)
api.include_router(providers.router)
app.include_router(api)


# ---- The website. In production (the Docker image) the built React site sits in
# frontend/dist and is served from the same address as the API, so the session cookie
# stays same-origin. Locally, Vite serves the site instead and this folder is absent.
if config.FRONTEND_DIST.is_dir():
    dist = config.FRONTEND_DIST.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        if path.startswith("api/"):
            raise errors.ApiError(404, "not_found", "Not found.")
        file = (dist / path).resolve()
        if path and file.is_file() and file.is_relative_to(dist):
            return FileResponse(file)
        # Every other URL (/dashboard, /live, ...) is a page of the React app.
        return FileResponse(dist / "index.html")
