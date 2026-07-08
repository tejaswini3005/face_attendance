from pydantic_settings import BaseSettings
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent


class Settings(BaseSettings):
    # PostgreSQL — override via .env
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "attendance_user"
    DB_PASSWORD: str = "strongpassword"
    DB_NAME: str = "attendance"

    # Qdrant
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "face_embeddings"
    QDRANT_URL: str = ""
    QDRANT_API_KEY: str = ""
    VECTOR_SIZE: int = 512

    # Security
    ALLOWED_ORIGINS: str = ""  # comma separated, empty = allow all
    JWT_SECRET: str  # required — no default, so a missing value fails startup loudly

    # Models
    MODEL_DIR: str = str(BASE_DIR / "models")
    YOLO_MODEL: str = str(BASE_DIR / "models" / "yolov12n-face.onnx")
    CVLFACE_MODEL: str = str(BASE_DIR / "models" / "cvlface" / "vit_base_kprpe.pt")
    SILENT_FACE_MODEL: str = str(
        BASE_DIR / "models" / "Silent-Face-Anti-Spoofing" / "resources" / "anti_spoof_models" / "2.7_80x80_MiniFASNetV2.pth"
    )
    DEPTH_MODEL: str = str(BASE_DIR / "models" / "depth_anything_v2_vits.onnx")

    # Thresholds
    MATCH_THRESHOLD: float = 0.62
    LIVENESS_THRESHOLD: float = 0.5

    # Debug — set DEBUG=false in .env for production
    DEBUG: bool = False
    DEBUG_IMAGE_DIR: str = "/tmp/face_debug"

    class Config:
        env_file = ".env"


settings = Settings()