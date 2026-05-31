import os
import sys
import cv2
import numpy as np
import onnxruntime as ort
from pathlib import Path
from ..config import settings

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SILENT_FACE_ROOT = BACKEND_ROOT / "models" / "Silent-Face-Anti-Spoofing"
ONNX_DIR = BACKEND_ROOT / "models" / "fasnet_onnx"

# Still need parse_model_name to get input size and scale per model
_sf_path = str(SILENT_FACE_ROOT)
if _sf_path not in sys.path:
    sys.path.insert(0, _sf_path)

from src.utility import parse_model_name
from src.generate_patches import CropImage


class SilentFaceLiveness:
    def __init__(self):
        print("[DEBUG] Loading MiniFASNet ONNX models...")

        if not ONNX_DIR.exists() or not list(ONNX_DIR.glob("*.onnx")):
            raise RuntimeError(
                f"ONNX models not found at {ONNX_DIR}. "
                "Run: python backend/convert_fasnet_onnx.py"
            )

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        self.sessions = []  # list of (session, h_input, w_input, scale)
        for onnx_path in sorted(ONNX_DIR.glob("*.onnx")):
            # derive input size from original filename convention
            # e.g. 2.7_80x80_MiniFASNetV2.onnx
            h, w, _, scale = parse_model_name(onnx_path.name.replace(".onnx", ".pth"))
            session = ort.InferenceSession(
                str(onnx_path),
                sess_options=opts,
                providers=["CPUExecutionProvider"]
            )
            self.sessions.append((session, h, w, scale))
            print(f"[DEBUG] Loaded ONNX: {onnx_path.name} input=({h}x{w}) scale={scale}")

        self.cropper = CropImage()
        print(f"[DEBUG] MiniFASNet ONNX ready — {len(self.sessions)} model(s)")

    def _preprocess(self, img_bgr: np.ndarray, h: int, w: int) -> np.ndarray:
        img = cv2.resize(img_bgr, (w, h))
        img = img.astype(np.float32)
        # ImageNet normalisation used by MiniFASNet
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32) * 255.0
        std  = np.array([0.229, 0.224, 0.225], dtype=np.float32) * 255.0
        img = (img - mean) / std
        img = np.transpose(img, (2, 0, 1))   # HWC → CHW
        return img[np.newaxis].astype(np.float32)  # add batch dim

    def check_liveness(self, full_image_bgr, bbox_x1y1x2y2, debug_id=None):
        x1, y1, x2, y2 = bbox_x1y1x2y2
        silentface_bbox = [int(x1), int(y1), int(x2 - x1), int(y2 - y1)]

        prediction = np.zeros((1, 3), dtype=np.float32)

        for session, h, w, scale in self.sessions:
            param = {
                "org_img": full_image_bgr,
                "bbox":    silentface_bbox,
                "scale":   scale,
                "out_w":   w,
                "out_h":   h,
                "crop":    True,
            }
            crop = self.cropper.crop(**param)
            inp  = self._preprocess(crop, h, w)

            input_name = session.get_inputs()[0].name
            out = session.run(None, {input_name: inp})[0]  # shape (1, 3)
            prediction += out

        # Softmax → live probability (class index 1)
        logits = prediction[0]
        exp    = np.exp(logits - logits.max())
        softmax = exp / exp.sum()
        live_prob = float(softmax[1])
        is_live   = int(np.argmax(softmax)) == 1

        if settings.DEBUG:
            print(f"[FASNET] live={is_live} live_prob={live_prob:.4f} "
                  f"softmax={softmax.round(4)}")

        return is_live, live_prob
