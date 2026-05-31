"""API router aggregating all endpoint routers.

Plans 02+ will add job-related routers here.
"""

from fastapi import APIRouter

from v2t2.api.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
