from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

# Resolve strictly within internal local models hierarchy
SERVICES_DIR = Path(__file__).resolve().parents[2]
DEPTH_MODEL_PATH = SERVICES_DIR / "models" / "depth_anything_v2_vits.onnx"

session = None

def _get_session() -> ort.InferenceSession:
    global session
    if session is None:
        # Enforce resource cap restrictions for shared cloud vCPUs
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        
        session = ort.InferenceSession(
            str(DEPTH_MODEL_PATH),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
    return session

def _run_depth_model(face_bgr: np.ndarray) -> np.ndarray:
    img = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
    img = cv2.resize(img, (518, 518))
    img = img.astype(np.float32) / 255.0
    img = np.transpose(img, (2, 0, 1))[np.newaxis]

    sess = _get_session()
    depth = sess.run(None, {sess.get_inputs()[0].name: img})[0].squeeze()

    d_min, d_max = float(depth.min()), float(depth.max())
    if d_max - d_min < 1e-6:
        return np.zeros_like(depth)

    return (depth - d_min) / (d_max - d_min)

def _global_std_score(norm_std: float) -> float:
    if norm_std < 0.15: return 0.05
    elif norm_std < 0.28: return 0.05 + (norm_std - 0.15) / 0.13 * 0.35
    elif norm_std < 0.38: return 0.40 + (norm_std - 0.28) / 0.10 * 0.40
    return min(0.80 + (norm_std - 0.38) * 2.0, 1.0)

def _regional_score(depth_norm: np.ndarray) -> float:
    h, w = depth_norm.shape
    cx_lo, cx_hi = int(w * 0.40), int(w * 0.60)
    cy_lo, cy_hi = int(h * 0.45), int(h * 0.65)

    top_region  = depth_norm[:int(h * 0.15), :]
    left_region = depth_norm[:, :int(w * 0.15)]
    right_region= depth_norm[:, int(w * 0.85):]

    centre_mean = float(np.mean(depth_norm[cy_lo:cy_hi, cx_lo:cx_hi]))
    periph_mean = float(np.mean(np.concatenate([top_region.ravel(), left_region.ravel(), right_region.ravel()])))
    diff = centre_mean - periph_mean

    if diff < -0.02: return 0.05
    elif diff < 0.05: return 0.25
    elif diff < 0.10: return 0.55
    elif diff < 0.18: return 0.80
    return 1.0

def _gradient_score(depth_norm: np.ndarray) -> float:
    depth_u8 = (depth_norm * 255).astype(np.uint8)
    grad_x = cv2.Sobel(depth_u8, cv2.CV_64F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(depth_u8, cv2.CV_64F, 0, 1, ksize=3)
    grad_mag = np.sqrt(grad_x ** 2 + grad_y ** 2)

    moderate_count = float(np.sum(grad_mag > 5)) + 1e-6
    sharpness_ratio = float(np.sum(grad_mag > 30)) / moderate_count

    if sharpness_ratio > 0.35: return 0.15
    elif sharpness_ratio > 0.20: return 0.45
    elif sharpness_ratio > 0.10: return 0.75
    return 1.0

def _histogram_entropy_score(depth_norm: np.ndarray) -> float:
    hist, _ = np.histogram(depth_norm.ravel(), bins=64, range=(0.0, 1.0), density=True)
    entropy  = float(-np.sum(hist * np.log2(hist + 1e-9)))
    if entropy < 3.5: return 0.1
    elif entropy < 4.5: return 0.35
    elif entropy < 5.5: return 0.70
    return 1.0

def _central_dominance_score(depth_norm: np.ndarray) -> float:
    h, w = depth_norm.shape
    max_y, max_x = np.unravel_index(np.argmax(depth_norm), depth_norm.shape)
    dist_from_centre = np.sqrt(((max_x / w) - 0.5) ** 2 + ((max_y / h) - 0.5) ** 2)

    if dist_from_centre < 0.20: return 1.0
    elif dist_from_centre < 0.35: return 0.7
    elif dist_from_centre < 0.45: return 0.4
    return 0.1

def check_depth(face_bgr: np.ndarray) -> float:
    depth_norm = _run_depth_model(face_bgr)
    norm_std   = float(np.std(depth_norm))

    s1_std    = _global_std_score(norm_std)
    s2_region = _regional_score(depth_norm)
    s3_grad   = _gradient_score(depth_norm)
    s4_hist   = _histogram_entropy_score(depth_norm)
    s5_centre = _central_dominance_score(depth_norm)

    if norm_std < 0.18 and s2_region < 0.30:
        return 0.05

    weights = {"std": 0.20, "region": 0.30, "grad": 0.15, "hist": 0.15, "centre": 0.20}
    final = (s1_std * weights["std"] + s2_region * weights["region"] +
             s3_grad * weights["grad"] + s4_hist * weights["hist"] + s5_centre * weights["centre"])
    return max(0.0, min(1.0, final))