import os
import sys
import cv2
import numpy as np
from pathlib import Path

from ..config import settings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SILENT_FACE_ROOT = PROJECT_ROOT / "Silent-Face-Anti-Spoofing"
MODEL_DIR = SILENT_FACE_ROOT / "resources" / "anti_spoof_models"

# Add the Silent-Face repo to sys.path so its `src` package is importable.
# This must happen before the imports below.
_sf_path = str(SILENT_FACE_ROOT)
if _sf_path not in sys.path:
    sys.path.insert(0, _sf_path)

from src.anti_spoof_predict import AntiSpoofPredict  # noqa: E402
from src.generate_patches import CropImage           # noqa: E402
from src.utility import parse_model_name             # noqa: E402


class SilentFaceLiveness:
    def __init__(self):
        self.device_id = 0 if __import__("torch").cuda.is_available() else -1
        print(f"[DEBUG] SilentFace using device_id={self.device_id}")

        self.model = AntiSpoofPredict(self.device_id)
        self.cropper = CropImage()
        self.debug = settings.DEBUG

        if self.debug:
            os.makedirs(settings.DEBUG_IMAGE_DIR, exist_ok=True)

    def check_liveness(self, face_bgr, debug_id=None):
        image = face_bgr.copy()
        prediction = np.zeros((1, 3))

        model_files = [f for f in os.listdir(MODEL_DIR) if f.endswith(".pth")]
        if not model_files:
            raise RuntimeError(f"No spoof models found in {MODEL_DIR}")

        for model_name in model_files:
            model_path = MODEL_DIR / model_name
            h_input, w_input, model_type, scale = parse_model_name(model_name)

            param = {
                "org_img": image,
                "bbox": [0, 0, image.shape[1], image.shape[0]],
                "scale": scale,
                "out_w": w_input,
                "out_h": h_input,
                "crop": True,
            }

            img_crop = self.cropper.crop(**param)
            prediction += self.model.predict(img_crop, str(model_path))

        label = int(np.argmax(prediction))
        confidence = float(prediction[0][label] / 2.0)
        is_live = (label == 1)

        print(f"[DEBUG] SilentFace => label={label}, conf={confidence:.3f}, is_live={is_live}")
        return is_live, confidence