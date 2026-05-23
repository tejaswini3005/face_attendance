import cv2
import numpy as np
import onnxruntime as ort
from ..config import settings


class LivenessDetector:

    def __init__(self):

        self.minifasnet = ort.InferenceSession(
            f"{settings.MODEL_DIR}/minifasnet.onnx",
            providers=[
                'CUDAExecutionProvider',
                'CPUExecutionProvider'
            ]
        )

        self.input_name = self.minifasnet.get_inputs()[0].name
        self.input_shape = self.minifasnet.get_inputs()[0].shape

        print("\n========== MODEL INFO ==========")
        print("Input Name :", self.input_name)
        print("Input Shape:", self.input_shape)
        print("================================\n")

    def softmax(self, x):

        exp_x = np.exp(x - np.max(x))
        return exp_x / exp_x.sum()

    def preprocess(self, face_bgr):

        req_h = self.input_shape[2]
        req_w = self.input_shape[3]

        face = cv2.resize(face_bgr, (req_w, req_h))

        # IMPORTANT:
        # YOUR MODEL EXPECTS RGB
        face = cv2.cvtColor(face, cv2.COLOR_BGR2RGB)

        # IMPORTANT:
        # YOUR MODEL EXPECTS [-1,1]
        face = (face.astype(np.float32) - 127.5) / 127.5

        # HWC -> CHW
        face = np.transpose(face, (2, 0, 1))

        # CHW -> NCHW
        face = np.expand_dims(face, axis=0)

        return face

    def check_liveness(self, face_bgr_raw):

        if face_bgr_raw is None:
            return False

        if face_bgr_raw.size == 0:
            return False

        try:

            tensor = self.preprocess(face_bgr_raw)

            outputs = self.minifasnet.run(
                None,
                {self.input_name: tensor}
            )[0]

            logits = outputs.flatten()

            probs = self.softmax(logits)

            print("\n========== LIVENESS RESULT ==========")

            for i, p in enumerate(probs):
                print(f"CLASS {i}: {p * 100:.2f}%")

            print("=====================================\n")

            # IMPORTANT:
            # YOUR ONNX MODEL USES:
            # INDEX 2 = REAL FACE

            real_confidence = float(probs[2])

            print(f"REAL CONFIDENCE: {real_confidence * 100:.2f}%")

            is_live = real_confidence >= settings.LIVENESS_THRESHOLD

            print(
                f"FINAL DECISION -> "
                f"{'REAL FACE' if is_live else 'SPOOF ATTACK'}"
            )

            return is_live

        except Exception as e:

            print(f"LIVENESS ERROR -> {str(e)}")

            return False