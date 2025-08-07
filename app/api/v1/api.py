from fastapi import APIRouter
from app.api.v1.endpoints import ps_commands

router = APIRouter()
router.include_router(ps_commands.router, prefix="/ps", tags=["powershell"])