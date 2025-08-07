from pydantic import BaseModel
from typing import Optional

class PowerShellCommand(BaseModel):
    command: str
    json_output: bool = True

class CommandResult(BaseModel):
    success: bool
    result: Optional[str] = None
    error: Optional[str] = None