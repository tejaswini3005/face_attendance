# services/antispoof.py
import cv2
import numpy as np
import onnxruntime as ort
from ..config import settings

class AntiSpoofDetector:
    def __init__(self, model_path=f"{settings.MODEL_DIR}/antispof.onnx"):
        self.session = ort.InferenceSession(
            model_path,
            providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
        )
        self.input_name = self.session.get_inputs()[0].name

    def preprocess(self, face_bgr_224):
        rgb = cv2.cvtColor(face_bgr_224, cv2.COLOR_BGR2RGB)
        img = (rgb.astype(np.float32) / 255.0 - 0.5) / 0.5   # normalize to [-1,1]
        img = np.transpose(img, (2,0,1))
        img = np.expand_dims(img, axis=0)
        return img

    def is_live(self, face_bgr_224, threshold=settings.LIVENESS_THRESHOLD):
        input_tensor = self.preprocess(face_bgr_224)
        outputs = self.session.run(None, {self.input_name: input_tensor})[0]
        # assume output is [batch, 2] logits or a single sigmoid score
        if outputs.shape[1] == 2:
            prob_live = 1 / (1 + np.exp(-outputs[0,1]))   # softmax on second class
        else:
            prob_live = 1 / (1 + np.exp(-outputs[0,0]))   # sigmoid
        return float(prob_live) >= threshold