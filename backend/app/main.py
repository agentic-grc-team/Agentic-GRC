from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.security.supabase import close_auth_client, start_auth_client


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Settings are otherwise loaded lazily on first use, so /health could answer OK while an
    # invalid configuration (e.g. an insecure remote model host) is still waiting to fail.
    get_settings()
    start_auth_client()
    try:
        yield
    finally:
        close_auth_client()


app = FastAPI(
    title="Agentic GRC API",
    description="Backend API for the Agentic GRC assessment platform.",
    version="0.1.0",
    lifespan=lifespan,
)

@app.middleware("http")
async def protect_api_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/api/v1" or request.url.path.startswith("/api/v1/"):
        # Assessment, evidence and report responses must not be retained by shared caches.
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
    return response


app.include_router(api_router, prefix="/api/v1")
