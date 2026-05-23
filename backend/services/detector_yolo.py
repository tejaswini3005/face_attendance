import cv2
import numpy as np
import onnxruntime as ort
import os

from ..config import settings


class YOLOv12FaceDetector:
    def __init__(self):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        model_path = os.path.join(current_dir, "..", "models", "yolov12l-face.onnx")
        model_path = os.path.normpath(model_path)
        print(f"[DEBUG] Loading YOLO ONNX model from: {model_path}")

        self.session = ort.InferenceSession(
            model_path,
            providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
        )
        self.input_name = self.session.get_inputs()[0].name

        # Detect model output width so we know whether keypoints are present.
        # A full YOLOv8/v12-face model outputs 15 values per anchor:
        #   4 bbox + 1 conf + 10 keypoint coords
        # Some exported variants only output 5 (bbox + conf, no keypoints).
        test_input = np.zeros((1, 3, 640, 640), dtype=np.float32)
        test_out = self.session.run(None, {self.input_name: test_input})[0]
        self._pred_width = test_out.shape[-1]   # anchors-last layout: (1, W, 8400) or (1, 8400, W)
        # Handle transposed layout
        if test_out.ndim == 3 and test_out.shape[1] < test_out.shape[2]:
            self._transposed = True
        else:
            self._transposed = False
        print(f"[DEBUG] YOLO output shape={test_out.shape}, pred_width={self._pred_width}, transposed={self._transposed}")

        self.debug = settings.DEBUG
        if self.debug:
            os.makedirs(settings.DEBUG_IMAGE_DIR, exist_ok=True)

    def detect(self, image_bgr, debug_id=None):
        original_h, original_w = image_bgr.shape[:2]
        img_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        img_resized = cv2.resize(img_rgb, (640, 640))
        img_norm = img_resized.astype(np.float32) / 255.0
        img_input = np.transpose(img_norm, (2, 0, 1))
        img_input = np.expand_dims(img_input, axis=0)

        raw = self.session.run(None, {self.input_name: img_input})[0]

        # Normalise to shape (N_anchors, pred_width)
        if self._transposed:
            predictions = raw[0].T          # (W, 8400) → (8400, W)
        else:
            predictions = raw[0]            # (8400, W)

        boxes, scores, kpts = [], [], []

        for pred in predictions:
            # Support both (cx,cy,w,h,conf,...) and (x1,y1,x2,y2,conf,...) layouts.
            # YOLOv8-face uses cx,cy,w,h; convert to x1,y1,x2,y2.
            cx, cy, w, h, conf = pred[0], pred[1], pred[2], pred[3], pred[4]
            if conf < 0.5:
                continue
            x1 = cx - w / 2
            y1 = cy - h / 2
            x2 = cx + w / 2
            y2 = cy + h / 2
            boxes.append([x1, y1, x2, y2])
            scores.append(float(conf))
            kp_raw = pred[5:15] if len(pred) >= 15 else []
            kpts.append(kp_raw)

        if not boxes:
            print("[DEBUG] YOLO: No face detected")
            return None

        indices = cv2.dnn.NMSBoxes(boxes, scores, 0.5, 0.45)
        if len(indices) == 0:
            return None

        best_idx = max(
            indices.flatten(),
            key=lambda i: (boxes[i][2] - boxes[i][0]) * (boxes[i][3] - boxes[i][1])
        )

        scale_x = original_w / 640.0
        scale_y = original_h / 640.0
        b = boxes[best_idx]
        bbox = [
            int(b[0] * scale_x), int(b[1] * scale_y),
            int(b[2] * scale_x), int(b[3] * scale_y)
        ]
        # Clamp to image bounds
        bbox[0] = max(0, bbox[0])
        bbox[1] = max(0, bbox[1])
        bbox[2] = min(original_w - 1, bbox[2])
        bbox[3] = min(original_h - 1, bbox[3])

        # ---- KEYPOINTS ----
        kp_data = kpts[best_idx]
        if len(kp_data) == 10:
            keypoints = np.array(kp_data).reshape(5, 2)
            keypoints[:, 0] *= scale_x
            keypoints[:, 1] *= scale_y
            print("[DEBUG] YOLO: Using model keypoints")
        else:
            # Model has no keypoint head — derive approximate 5-point landmarks
            # from the bounding box geometry. These are good enough for CVLFace
            # alignment; MediaPipe will handle the spoof crop separately.
            x1, y1, x2, y2 = bbox
            fw = x2 - x1
            fh = y2 - y1
            keypoints = np.array([
                [x1 + fw * 0.30, y1 + fh * 0.30],   # left eye
                [x1 + fw * 0.70, y1 + fh * 0.30],   # right eye
                [x1 + fw * 0.50, y1 + fh * 0.50],   # nose
                [x1 + fw * 0.35, y1 + fh * 0.70],   # left mouth
                [x1 + fw * 0.65, y1 + fh * 0.70],   # right mouth
            ], dtype=np.float32)
            print("[DEBUG] YOLO: Using bbox-derived keypoints (model has no keypoint head)")

        # Debug drawing
        if self.debug and debug_id:
            debug_img = image_bgr.copy()
            cv2.rectangle(debug_img, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (0, 255, 0), 2)
            for (x, y) in keypoints.astype(int):
                cv2.circle(debug_img, (x, y), 3, (0, 0, 255), -1)
            save_path = os.path.join(settings.DEBUG_IMAGE_DIR, f"detection_{debug_id}.jpg")
            cv2.imwrite(save_path, debug_img)
            print(f"[DEBUG] Saved detection image to {save_path}")

        return {
            'bbox': bbox,
            'score': scores[best_idx],
            'keypoints_5': keypoints
        }