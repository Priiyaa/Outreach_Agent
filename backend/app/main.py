"""FastAPI entry point.  Run from backend/:  uvicorn app.main:app --reload   (docs at /docs)"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router
from .core import keep_awake
from .core.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    keep_awake.start(settings.render_external_url, settings.keep_awake_minutes)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Outreach Agent API", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def note_activity(request: Request, call_next):
        keep_awake.note_request()  # someone is using the board: no keep-awake ping needed for a while
        return await call_next(request)

    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                       allow_methods=["*"], allow_headers=["*"])
    app.include_router(router)
    return app


app = create_app()
