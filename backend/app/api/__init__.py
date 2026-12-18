from fastapi import APIRouter

from app.api.routes_auth import router as auth_router
from app.api.routes_demo import router as demo_router
from app.api.routes_projects import router as projects_router
from app.api.routes_replays import router as replays_router
from app.api.routes_traces import router as traces_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(projects_router)
api_router.include_router(traces_router)
api_router.include_router(replays_router)
api_router.include_router(demo_router)
