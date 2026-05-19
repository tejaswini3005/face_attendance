import cv2
import numpy as np
import insightface
from insightface.app import FaceAnalysis
from insightface.utils.face_align import norm_crop

class FaceDetector:
    def __init__(self):
        self.app = FaceAnalysis(
            name="buffalo_s",
            root="models",
            providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
        )
        self.app.prepare(ctx_id=0, det_size=(640, 640))

    def process_frame(self, image_bgr):
        faces = self.app.get(image_bgr)
        print("DEBUG -> detected faces:", len(faces))

        if not faces:
            print("DEBUG -> No faces returned from InsightFace")
            return None, None

        largest = max(
            faces,
            key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1])
        )

        print("DEBUG -> bbox:", largest.bbox)
        print("DEBUG -> has kps:", hasattr(largest, "kps"))

        if not hasattr(largest, "kps") or largest.kps is None:
            print("DEBUG -> kps is missing")
            return None, None

        # Landmark-based alignment for recognition (112x112)
        aligned_face_sface = norm_crop(image_bgr, largest.kps, image_size=112)

        # Liveness crop calculation
        h, w = image_bgr.shape[:2]
        x1, y1, x2, y2 = map(int, largest.bbox)

        box_w = x2 - x1
        box_h = y2 - y1
        scale_factor = 2.7
        center_x = x1 + box_w / 2.0
        center_y = y1 + box_h / 2.0

        new_w = box_w * scale_factor
        new_h = box_h * scale_factor

        nx1 = int(center_x - new_w / 2.0)
        ny1 = int(center_y - new_h / 2.0)
        nx2 = int(center_x + new_w / 2.0)
        ny2 = int(center_y + new_h / 2.0)

        pad_left = max(0, -nx1)
        pad_top = max(0, -ny1)
        pad_right = max(0, nx2 - w)
        pad_bottom = max(0, ny2 - h)

        crop_x1 = max(0, nx1)
        crop_y1 = max(0, ny1)
        crop_x2 = min(w, nx2)
        crop_y2 = min(h, ny2)

        if (crop_x2 - crop_x1) <= 0 or (crop_y2 - crop_y1) <= 0:
            print("DEBUG -> Invalid crop dimensions")
            return None, None

        face_patch_raw = image_bgr[crop_y1:crop_y2, crop_x1:crop_x2]

        if pad_left > 0 or pad_top > 0 or pad_right > 0 or pad_bottom > 0:
            face_patch_raw = cv2.copyMakeBorder(
                face_patch_raw,
                pad_top, pad_bottom, pad_left, pad_right,
                cv2.BORDER_CONSTANT,
                value=[0, 0, 0]
            )

        # 🔴 FIX: Do not downsample to 80x80. Return the high-quality raw patch
        # so the anti-spoofing model has access to sharp details and high-frequency textures.
        return aligned_face_sface, face_patch_raw