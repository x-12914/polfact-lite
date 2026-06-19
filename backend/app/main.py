"""
Fact Checker AI - Main Application Entry Point
Runs without Docker, Celery, Redis, or PostgreSQL.
Uses SQLite for database and FastAPI BackgroundTasks for async jobs.
"""
import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.api.api import api_router
from app.core.config import settings
from app.db.session import engine, Base
import app.models

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create tables and seed the default admin user on startup."""
    Base.metadata.create_all(bind=engine)

    from app.db.session import SessionLocal
    from app.services import user as user_service
    from app.schemas.user import UserCreate
    from app.models.user import UserRole

    db = SessionLocal()
    try:
        existing = user_service.get_user_by_email(db, email=settings.FIRST_SUPERUSER)
        if not existing:
            admin = UserCreate(
                email=settings.FIRST_SUPERUSER,
                password=settings.FIRST_SUPERUSER_PASSWORD,
                name="Admin",
                role=UserRole.ADMIN,
            )
            user_service.create_user(db, obj_in=admin)
            logger.info(f"Created default admin: {settings.FIRST_SUPERUSER}")
    finally:
        db.close()

    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)

# CORS — never combine a wildcard origin with credentials. Use the configured
# origins; in development fall back to common localhost dev servers.
cors_origins = list(settings.BACKEND_CORS_ORIGINS)
if not cors_origins and not settings.is_production:
    cors_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    logger.warning("No BACKEND_CORS_ORIGINS configured — cross-origin requests are blocked.")

# Include API routes
app.include_router(api_router, prefix=settings.API_V1_STR)


# Health check
@app.get("/api/v1/health")
async def health_check():
    return {"status": "healthy", "mode": "lite"}


# Custom StaticFiles to inject CORS headers for media streaming
class CORSStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        allowed = cors_origins[0] if cors_origins else ""
        if allowed:
            response.headers["Access-Control-Allow-Origin"] = allowed
        response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "*"
        return response


# Ensure UPLOAD_DIR is an absolute path to avoid PM2/systemd CWD issues
UPLOAD_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", settings.UPLOAD_DIR))
os.makedirs(UPLOAD_PATH, exist_ok=True)

app.mount(f"/{settings.UPLOAD_DIR}", CORSStaticFiles(directory=UPLOAD_PATH), name=settings.UPLOAD_DIR)
