from __future__ import annotations

import logging

import redis
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from app.api.routes import documents
from app.core.config import settings
from app.core.security import SecurityHeadersMiddleware, limiter
from app.db.session import engine

logger = logging.getLogger(__name__)

app = FastAPI(
    title="AI Document Intelligence System",
    version="1.0.0",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


@app.get("/health", tags=["Health"])
def health_check() -> JSONResponse:
    db_status = "down"
    redis_status = "down"

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "up"
    except Exception:
        logger.exception("Health check failed for PostgreSQL")

    try:
        client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
        if client.ping():
            redis_status = "up"
    except Exception:
        logger.exception("Health check failed for Redis")

    healthy = db_status == "up" and redis_status == "up"
    payload = {
        "status": "ok" if healthy else "degraded",
        "database": db_status,
        "redis": redis_status,
    }
    return JSONResponse(
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload,
    )


app.include_router(documents.router)
