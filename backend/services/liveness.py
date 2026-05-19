import cv2
import numpy as np
import onnxruntime as ort
import urllib.request
import os
from ..config import settings

class LivenessDetector:
    def __init__(self):
        self.model_path = f"{settings.MODEL_DIR}/deep_pix_bis.onnx"
        
        if not os.path.exists(self.model_path):
            print(f"Downloading DeepPixBiS Anti-Spoofing model to {self.model_path}...")
            url = "https://github.com/ffletcherr/face-recognition-liveness/releases/download/v0.1/OULU_Protocol_2_model_0_0.onnx"
            urllib.request.urlretrieve(url, self.model_path)
            print("Download complete.")

        self.session = ort.InferenceSession(
            self.model_path,
            providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
        )
        self.input_name = self.session.get_inputs()[0].name

    def check_liveness(self, face_bgr):
        if face_bgr is None or face_bgr.size == 0:
            return False

        # DeepPixBiS requires 224x224 resolution to extract high-res skin textures
        rgb = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (224, 224))
        
        # Standard ImageNet normalization parameters required by DeepPixBiS
        tensor = resized.astype(np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        tensor = (tensor - mean) / std
        
        tensor = np.transpose(tensor, (2, 0, 1))
        tensor = np.expand_dims(tensor, axis=0)

        outputs = self.session.run(None, {self.input_name: tensor})
        
        # DeepPixBiS outputs a spatial map matrix; we average it to get the raw live score
        score = float(np.mean(outputs[0]))
        
        # Read threshold from config, defaulting to 0.40 if not found
        threshold = getattr(settings, 'LIVENESS_THRESHOLD', 0.40)
        
        # Print verification logs to console for real-time monitoring
        print(f"🔍 DEBUG LIVENESS -> Raw Score: {score:.4f} | Allowed Threshold: {threshold}")
        
        return bool(score >= threshold)