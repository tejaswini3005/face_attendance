import cv2
import numpy as np
import onnxruntime as ort
import os
from ..config import settings

class YOLOv12FaceDetector:
    def __init__(self):
        # Explicit absolute path alignment to local models folder
        backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        model_path = os.path.join(backend_dir, "models", "yolov12n-face.onnx")
        print(f"[DEBUG] Loading YOLO ONNX model from: {model_path}")

        # Optimize for low-resource cloud CPUs (prevents thread-pool thrashing)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL

        # Check for CUDA safely, default to CPU immediately to protect 4GB RAM
        providers = ['CPUExecutionProvider']
        if ort.get_device() == 'GPU':
            providers.insert(0, 'CUDAExecutionProvider')

        self.session = ort.InferenceSession(model_path, sess_options=opts, providers=providers)
        self.input_name = self.session.get_inputs()[0].name

        test_input = np.zeros((1, 3, 640, 640), dtype=np.float32)
        test_out = self.session.run(None, {self.input_name: test_input})[0]
        
        if test_out.ndim == 3 and test_out.shape[1] < test_out.shape[2]:
            self._transposed = True
            self._pred_width = test_out.shape[1]
        else:
            self._transposed = False
            self._pred_width = test_out.shape[-1]
            
        print(f"[DEBUG] YOLO initialized successfully. Output shape={test_out.shape}, pred_width={self._pred_width}, transposed={self._transposed}")
        self.debug = settings.DEBUG

    def detect(self, image_bgr, debug_id=None):
        original_h, original_w = image_bgr.shape[:2]
        img_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        img_resized = cv2.resize(img_rgb, (640, 640))
        img_norm = img_resized.astype(np.float32) / 255.0
        img_input = np.transpose(img_norm, (2, 0, 1))
        img_input = np.expand_dims(img_input, axis=0)

        raw = self.session.run(None, {self.input_name: img_input})[0]

        if self._transposed:
            predictions = raw[0].T
        else:
            predictions = raw[0]

        confs = predictions[:, 4]
        valid_mask = confs >= 0.5
        valid_preds = predictions[valid_mask]

        if len(valid_preds) == 0:
            return None

        scores = valid_preds[:, 4].astype(float).tolist()

        if self._pred_width == 6:
            x1, y1, x2, y2 = valid_preds[:, 0], valid_preds[:, 1], valid_preds[:, 2], valid_preds[:, 3]
            w, h = x2 - x1, y2 - y1
        else:
            cx, cy, w, h = valid_preds[:, 0], valid_preds[:, 1], valid_preds[:, 2], valid_preds[:, 3]
            x1, y1, x2, y2 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

        boxes = np.column_stack((x1, y1, x2, y2)).tolist()
        nms_boxes = np.column_stack((x1, y1, w, h)).tolist()

        indices = cv2.dnn.NMSBoxes(nms_boxes, scores, 0.5, 0.45)
        if len(indices) == 0:
            return None

        indices = indices.flatten() if isinstance(indices, np.ndarray) else [int(i) for i in indices]
        best_idx = max(indices, key=lambda i: scores[i])

        scale_x, scale_y = original_w / 640.0, original_h / 640.0
        b = boxes[best_idx]
        bbox = [max(0, int(b[0] * scale_x)), max(0, int(b[1] * scale_y)),
                min(original_w - 1, int(b[2] * scale_x)), min(original_h - 1, int(b[3] * scale_y))]

        if self._pred_width >= 15:
            kp_data = valid_preds[best_idx, 5:15]
        else:
            kp_data = []

        if len(kp_data) == 10:
            keypoints = np.array(kp_data).reshape(5, 2)
            keypoints[:, 0] *= scale_x
            keypoints[:, 1] *= scale_y
        else:
            # YOLO has no keypoints — always try MediaPipe first (much more accurate)
            keypoints = None
            try:
                from ..utils.alignment import get_face_landmarks
                mp_kps = get_face_landmarks(image_bgr)
                if mp_kps is not None and isinstance(mp_kps, dict):
                    kp_arr = np.array([mp_kps['left_eye'], mp_kps['right_eye'], mp_kps['nose'],
                                       mp_kps['mouth_left'], mp_kps['mouth_right']], dtype=np.float32)
                    if not np.isnan(kp_arr).any():
                        keypoints = kp_arr
                        print(f"[YOLO] Using MediaPipe landmarks (YOLO has no keypoints)")
            except Exception as e:
                print(f"[YOLO] MediaPipe failed: {e}")

            if keypoints is None:
                x1_b, y1_b, x2_b, y2_b = bbox
                fw, fh = x2_b - x1_b, y2_b - y1_b
                print(f"[YOLO] Falling back to geometry landmarks")
                keypoints = np.array([[x1_b + fw * 0.3, y1_b + fh * 0.3], [x1_b + fw * 0.7, y1_b + fh * 0.3],
                                      [x1_b + fw * 0.5, y1_b + fh * 0.5], [x1_b + fw * 0.35, y1_b + fh * 0.7],
                                      [x1_b + fw * 0.65, y1_b + fh * 0.7]], dtype=np.float32)

        return {'bbox': bbox, 'score': scores[best_idx], 'keypoints_5': keypoints}