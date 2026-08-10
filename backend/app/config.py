from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    app_name: str = "NSE Swing Screener API v2"
    debug: bool = False
    cors_origins: List[str] = ["http://localhost:3000", "http://localhost:3001"]
    host: str = "0.0.0.0"
    port: int = 8000

    model_config = {"env_prefix": "V2_"}


settings = Settings()
