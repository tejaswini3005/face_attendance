from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "attendance_user"
    DB_PASSWORD: str = "strongpassword"
    DB_NAME: str = "attendance"
    MATCH_THRESHOLD: float = 0.40
    LIVENESS_THRESHOLD: float = 0.30
    MODEL_DIR: str = "models"

    class Config:
        env_file = ".env"   # will look in current working directory (project root)

settings = Settings()
