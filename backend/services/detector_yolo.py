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

        # Configure ONNX to play nicely with PyTorch by limiting its VRAM allocation
        cuda_options = {
            "device_id": 0,
            "arena_extend_strategy": "kNextPowerOfTwo",
            "gpu_mem_limit": 1 * 1024 * 1024 * 1024,  # Limit ONNX to 1 GB of VRAM
            "cudnn_conv_algo_search": "EXHAUSTIVE",
            "do_copy_in_default_stream": True,
        }

        self.session = ort.InferenceSession(
            model_path,
            providers=[
                ('CUDAExecutionProvider', cuda_options),
                'CPUExecutionProvider'
            ]
        )
        self.input_name = self.session.get_inputs()[0].name

        test_input = np.zeros((1, 3, 640, 640), dtype=np.float32)
        test_out = self.session.run(None, {self.input_name: test_input})[0]
        
        # Handle transposed layout and correctly track attribute width
        if test_out.ndim == 3 and test_out.shape[1] < test_out.shape[2]:
            self._transposed = True
            self._pred_width = test_out.shape[1]
        else:
            self._transposed = False
            self._pred_width = test_out.shape[-1]
            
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

        # Normalize to shape (N_anchors, pred_width)
        if self._transposed:
            predictions = raw[0].T
            confs = predictions[:, 4]
            max_conf = float(np.max(confs))
            high_conf_mask = confs > 0.5
            num_candidates = int(np.sum(high_conf_mask))
            print(f"[DEBUG] YOLO max confidence ={max_conf:.4f}, candidates >0.5 = {num_candidates}")
            
            if num_candidates == 0:
                print("[DEBUG] No bounding boxes pass confidence threshold. Check input image or model threshold.")
            
            if self.debug and debug_id:
                resized_debug_path = f"/tmp/yolo_resized_{debug_id}.png"
                cv2.imwrite(resized_debug_path, cv2.cvtColor(img_resized, cv2.COLOR_RGB2BGR))
                print(f"[DEBUG] Saved YOLO input (640x640 BGR-corrected) to {resized_debug_path}")
        else:
            predictions = raw[0]            # (300, 6) or (8400, W)

        # Vectorized Pre-filtering (Index 4 is score/conf in both layouts)
        confs = predictions[:, 4]
        valid_mask = confs >= 0.5
        valid_preds = predictions[valid_mask]

        if len(valid_preds) == 0:
            print("[DEBUG] YOLO: No face detected")
            return None

        scores = valid_preds[:, 4].astype(float).tolist()

        # ---- Dynamic Layout Parsing ----
        if self._pred_width == 6:
            # End-to-End Format: Already [x1, y1, x2, y2]
            x1 = valid_preds[:, 0]
            y1 = valid_preds[:, 1]
            x2 = valid_preds[:, 2]
            y2 = valid_preds[:, 3]
            w = x2 - x1
            h = y2 - y1
        else:
            # Anchor-based Format: [cx, cy, w, h]
            cx = valid_preds[:, 0]
            cy = valid_preds[:, 1]
            w = valid_preds[:, 2]
            h = valid_preds[:, 3]
            x1 = cx - w / 2
            y1 = cy - h / 2
            x2 = cx + w / 2
            y2 = cy + h / 2

        # Format arrays for final processing
        boxes = np.column_stack((x1, y1, x2, y2)).tolist()
        nms_boxes = np.column_stack((x1, y1, w, h)).tolist()

        indices = cv2.dnn.NMSBoxes(nms_boxes, scores, 0.5, 0.45)
        if len(indices) == 0:
            return None

        if isinstance(indices, np.ndarray):
            indices = indices.flatten()
        else:
            indices = [int(i) for i in indices]

        best_idx = max(
            indices,
            key=lambda i: (boxes[i][2] - boxes[i][0]) * (boxes[i][3] - boxes[i][1])
        )

        scale_x = original_w / 640.0
        scale_y = original_h / 640.0
        b = boxes[best_idx]
        bbox = [
            int(b[0] * scale_x), int(b[1] * scale_y),
            int(b[2] * scale_x), int(b[3] * scale_y)
        ]
        
        # Clamp coordinates to image boundaries
        bbox[0] = max(0, bbox[0])
        bbox[1] = max(0, bbox[1])
        bbox[2] = min(original_w - 1, bbox[2])
        bbox[3] = min(original_h - 1, bbox[3])

        # ---- Keypoints Extract ----
        if self._pred_width >= 15:
            kp_data = valid_preds[best_idx, 5:15]
        else:
            kp_data = []  # e2e models with width 6 don't package raw keypoints

        if len(kp_data) == 10:
            keypoints = np.array(kp_data).reshape(5, 2)
            keypoints[:, 0] *= scale_x
            keypoints[:, 1] *= scale_y
            print("[DEBUG] YOLO: Using model keypoints")
        else:
            print("[DEBUG] YOLO: No keypoints from model. Falling back to MediaPipe...")
            try:
                from ..utils.alignment import get_face_landmarks 
                
                mp_kps = get_face_landmarks(image_bgr)
                
                if isinstance(mp_kps, dict):
                    key_list = [
                        mp_kps.get('left_eye', mp_kps.get('left_eye_center')),
                        mp_kps.get('right_eye', mp_kps.get('right_eye_center')),
                        mp_kps.get('nose', mp_kps.get('nose_tip')),
                        mp_kps.get('mouth_left', mp_kps.get('left_lip')),
                        mp_kps.get('mouth_right', mp_kps.get('right_lip'))
                    ]
                    
                    if all(k is not None for k in key_list):
                        keypoints = np.array(key_list, dtype=np.float32)
                        print("[DEBUG] YOLO: Successfully mapped true facial landmarks from Dict")
                    else:
                        raise ValueError("Missing keys in landmark dictionary")

                elif isinstance(mp_kps, (list, tuple, np.ndarray)) and len(mp_kps) == 5:
                    keypoints = np.array(mp_kps, dtype=np.float32)
                    print("[DEBUG] YOLO: Successfully mapped true facial landmarks from List")
                else:
                    raise ValueError("Unrecognized landmark format")

            except Exception as e:
                print(f"[DEBUG] MediaPipe fallback failed ({e}). Using bbox math.")
                x1_b, y1_b, x2_b, y2_b = bbox
                fw = x2_b - x1_b
                fh = y2_b - y1_b
                keypoints = np.array([
                    [x1_b + fw * 0.30, y1_b + fh * 0.30],   # left eye
                    [x1_b + fw * 0.70, y1_b + fh * 0.30],   # right eye
                    [x1_b + fw * 0.50, y1_b + fh * 0.50],   # nose
                    [x1_b + fw * 0.35, y1_b + fh * 0.70],   # left mouth
                    [x1_b + fw * 0.65, y1_b + fh * 0.70],   # right mouth
                ], dtype=np.float32)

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