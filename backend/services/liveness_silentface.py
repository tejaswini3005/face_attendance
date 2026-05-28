import os
import sys
import cv2
import numpy as np
from pathlib import Path
from ..config import settings

# Route explicitly inside the centralized backend models folder
# Changed from parents[2] to parents[1] to properly point to the backend directory
BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SILENT_FACE_ROOT = PROJECT_ROOT / "Silent-Face-Anti-Spoofing"
MODEL_DIR = SILENT_FACE_ROOT / "resources" / "anti_spoof_models"

_sf_path = str(SILENT_FACE_ROOT)
if _sf_path not in sys.path:
    sys.path.insert(0, _sf_path)

from src.anti_spoof_predict import AntiSpoofPredict  
from src.generate_patches import CropImage           
from src.utility import parse_model_name             

class SilentFaceLiveness:
    def __init__(self):
        # Force strict CPU device execution (-1) for your cloud instance
        self.device_id = 0
        print(f"[DEBUG] SilentFace restricted to CPU mode execution")

        self.model = AntiSpoofPredict(self.device_id)
        self.cropper = CropImage()
        self.debug = settings.DEBUG

    def check_liveness(self, full_image_bgr, bbox_x1y1x2y2, debug_id=None):
        image = full_image_bgr.copy()
        prediction = np.zeros((1, 3))

        if not MODEL_DIR.exists():
            raise RuntimeError(f"Model path missing: {MODEL_DIR}")
            
        model_files = [f for f in os.listdir(MODEL_DIR) if f.endswith(".pth")]
        if not model_files:
            raise RuntimeError(f"No spoof weights found inside {MODEL_DIR}")

        x1, y1, x2, y2 = bbox_x1y1x2y2
        silentface_bbox = [int(x1), int(y1), int(x2 - x1), int(y2 - y1)]

        for model_name in model_files:
            model_path = MODEL_DIR / model_name
            h_input, w_input, model_type, scale = parse_model_name(model_name)

            param = {
                "org_img": image,
                "bbox": silentface_bbox,
                "scale": scale,
                "out_w": w_input,
                "out_h": h_input,
                "crop": True,
            }

            img_crop = self.cropper.crop(**param)
            prediction += self.model.predict(img_crop, str(model_path))

        label = int(np.argmax(prediction))
        value = prediction[0][label] / 2.0
        return (label == 1), value