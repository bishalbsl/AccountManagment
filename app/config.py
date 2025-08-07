from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_id: str
    cert_thumbprint: str
    organization: str
    max_sessions: int = 3
    
    class Config:
        env_file = ".env"

config = Settings()