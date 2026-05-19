import onnxruntime as ort
import numpy as np
import cv2
from ..config import settings

class FaceRecognizer:
    def __init__(self, model_path=f"{settings.MODEL_DIR}/sface.onnx"):
        self.session = ort.InferenceSession(
            model_path,
            providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
        )
        self.input_name = self.session.get_inputs()[0].name

    def preprocess(self, aligned_face_bgr):
        # The face is now 112x112 BGR, just convert to RGB and normalize as before
        rgb = cv2.cvtColor(aligned_face_bgr, cv2.COLOR_BGR2RGB)
        tensor = (rgb.astype(np.float32) / 255.0 - 0.5) / 0.5
        tensor = np.transpose(tensor, (2, 0, 1))
        tensor = np.expand_dims(tensor, axis=0)
        return tensor
    
    def get_embedding(self, aligned_face_bgr):
        input_tensor = self.preprocess(aligned_face_bgr)
        embedding = self.session.run(None, {self.input_name: input_tensor})[0]
        embedding = embedding / np.linalg.norm(embedding)
        return embedding.flatten()