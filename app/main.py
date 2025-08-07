from fastapi import FastAPI
from app.api.v1.api import router
from app.connections.session_manager import session_pool
from app.logging_config import configure_logging

app = FastAPI(
    title="Exchange PowerShell API",
    description="API for executing Exchange Online PowerShell commands",
    version="1.0.0"
)

configure_logging()

app.include_router(router, prefix="/api/v1")

@app.on_event("shutdown")
async def shutdown_event():
    session_pool.cleanup()