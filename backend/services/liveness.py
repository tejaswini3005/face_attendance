import cv2
import numpy as np
import onnxruntime as ort
from ..config import settings

class LivenessDetector:
    def __init__(self):
        self.minifasnet = ort.InferenceSession(
            f"{settings.MODEL_DIR}/minifasnet.onnx",
            providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
        )

    def check_liveness(self, face_bgr_80x80):
        rgb = cv2.cvtColor(face_bgr_80x80, cv2.COLOR_BGR2RGB)
        tensor = (rgb.astype(np.float32) - 127.5) / 127.5
        tensor = np.transpose(tensor, (2, 0, 1))
        tensor = np.expand_dims(tensor, axis=0)

        outputs = self.minifasnet.run(None, {"input": tensor})[0]
        scores = outputs.flatten()

        # Compute softmax over all logits to convert them into real probabilities
        exp = np.exp(scores - np.max(scores))
        probs = exp / exp.sum()

        if len(probs) == 3:
            # Index 0: Fake 2D, Index 1: Real Face, Index 2: Fake 3D
            real_confidence = float(probs[1])
            return real_confidence >= settings.LIVENESS_THRESHOLD
        elif len(probs) == 2:
            # Fallback for binary model variations
            return float(probs[1]) >= settings.LIVENESS_THRESHOLD
        else:
            # Fallback for structural scalars
            return float(probs[0]) <= settings.LIVENESS_THRESHOLD