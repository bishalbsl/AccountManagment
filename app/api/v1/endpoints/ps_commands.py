from fastapi import APIRouter, HTTPException
from app.models.schemas import PowerShellCommand, CommandResult
from app.connections.session_manager import session_pool
import logging

logger = logging.getLogger(__name__)
router = APIRouter()

@router.get("/test")
async def test_connection():
    """Test basic PowerShell connectivity"""
    try:
        with session_pool.get_session() as session:
            # Simple test command
            result = session.execute("Get-Date", json_output=False)
            return {"success": True, "result": result}
    except Exception as e:
        logger.error(f"Connection test failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Connection test failed: {str(e)}")

@router.post("/execute", response_model=CommandResult)
async def execute_powershell(cmd: PowerShellCommand):
    try:
        logger.info(f"Received command: {cmd.command}")
        with session_pool.get_session() as session:
            result = session.execute(cmd.command, cmd.json_output)
            logger.info(f"Executed command: {cmd.command}, Result length: {len(result)} characters")
            if result.strip():
                return CommandResult(success=True, result=result)
            else:
                logger.warning(f"Command returned empty result: {cmd.command}")
                return CommandResult(success=True, result="No data returned", error="Command executed successfully but returned no data")
    except Exception as e:
        logger.error(f"Error executing command '{cmd.command}': {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"PowerShell execution failed: {str(e)}")