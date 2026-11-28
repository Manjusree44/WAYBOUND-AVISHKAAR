"""Single FastAPI entry point for the WAYBOUND backend."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers.submissions import router as submissions_router
from config import settings
from routers.catalog import router as catalog_router
from routers.discovery import router as discovery_router
from routers.health import router as health_router

app = FastAPI(
    title=settings.APP_TITLE,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(catalog_router)
app.include_router(discovery_router)
app.include_router(submissions_router)
