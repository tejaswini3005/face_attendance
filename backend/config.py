from pydantic_settings import BaseSettings
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent          # .../face-attendance-system/backend
PROJECT_ROOT = BASE_DIR.parent                      # .../face-attendance-system


class Settings(BaseSettings):
    # PostgreSQL
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "attendance_user"
    DB_PASSWORD: str = "strongpassword"
    DB_NAME: str = "attendance"

    # Qdrant
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "face_embeddings"
    VECTOR_SIZE: int = 512

    # Models
    MODEL_DIR: str = str(BASE_DIR / "models")
    YOLO_MODEL: str = str(BASE_DIR / "models" / "yolov12n-face.onnx")  
    CVLFACE_MODEL: str = str(BASE_DIR / "models" / "cvlface" / "vit_base_kprpe.pt")
    SILENT_FACE_MODEL: str = str(
        BASE_DIR / "models" / "Silent-Face-Anti-Spoofing" / "resources" / "anti_spoof_models" / "2.7_80x80_MiniFASNetV2.pth"
    ) 
    DEPTH_MODEL: str = str(BASE_DIR / "models" / "depth_anything_v2_vits.onnx")

    # Thresholds
    # Use a stricter cosine similarity threshold for stable face matching.
    # Raise this value to reduce false accepts for visually similar faces.
    MATCH_THRESHOLD: float = 0.85
    LIVENESS_THRESHOLD: float = 0.5

    # Debug
    DEBUG: bool = True
    DEBUG_IMAGE_DIR: str = "/tmp/face_debug"

    class Config:
        env_file = ".env"


settings = Settings()   