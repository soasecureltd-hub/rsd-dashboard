"""FastAPI main application"""
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.db import engine
from app.routes import risk
from app.routes import auth as auth_routes
from app.routes import agent as agent_routes
from app.routes import vision as vision_routes

# Sentry (only if DSN is configured)
if settings.SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        integrations=[FastApiIntegration(), SqlalchemyIntegration()],
        traces_sample_rate=0.2,
        environment="development" if settings.DEBUG else "production",
    )

# Schema is managed by Alembic: run `python -m app.migrate` before starting.

# Log the database kind (never the URL: it holds the password).
logging.getLogger("uvicorn.error").info("Database: %s", engine.url.get_backend_name())

app = FastAPI(title=settings.API_TITLE, version=settings.API_VERSION, debug=settings.DEBUG)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets the cross-origin frontend read the PDF filename on report downloads.
    expose_headers=["Content-Disposition"],
)

# Camera agents upload one JPEG (<= 300 KB) per event. Refuse bigger bodies from the
# Content-Length header, before the form is parsed or the key is checked, so nobody
# can make the server spool large uploads to disk.
AGENT_MAX_BODY = 400_000


@app.middleware("http")
async def limit_agent_uploads(request: Request, call_next):
    if request.method == "POST" and request.url.path.startswith("/api/agent/"):
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return JSONResponse({"detail": "Content-Length required."}, status_code=411)
        if int(length) > AGENT_MAX_BODY:
            return JSONResponse({"detail": "Request too large."}, status_code=413)
    return await call_next(request)


app.include_router(auth_routes.router)
app.include_router(risk.router)
app.include_router(agent_routes.router)
app.include_router(vision_routes.router)


@app.get("/")
def read_root():
    return {
        "message": "Risk-Security Diagnostic API",
        "version": settings.API_VERSION,
        "docs": "/docs",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
