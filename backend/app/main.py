"""MedAid API. Run from backend/:

    uvicorn app.main:app --reload

Live API docs: http://localhost:8000/docs
"""

import logging

from fastapi import APIRouter, FastAPI

from .core import errors
from .routers import auth, me, providers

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
api.include_router(providers.router)
app.include_router(api)
