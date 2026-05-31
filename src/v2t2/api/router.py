"""API router aggregating all endpoint routers."""

from fastapi import APIRouter

from v2t2.api.health import router as health_router
from v2t2.api.jobs import router as jobs_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(jobs_router)
