from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEPTH_MODEL_PATH = PROJECT_ROOT / "backend" / "models" / "depth_anything_v2_vits.onnx"

session = None


def _get_session():
    global session
    if session is None:
        session = ort.InferenceSession(
            str(DEPTH_MODEL_PATH),
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"]
        )
    return session


def check_depth(face_bgr):
    """
    Estimate depth variation across the face crop.

    A real 3D face has significant depth variation across the surface
    (nose protrudes, eyes recede, etc.).  A flat screen/photo/printout
    produces a nearly uniform depth map.

    The raw depth output of Depth-Anything-v2-ViT-S is in an arbitrary
    relative scale.  We normalise the map to [0,1] before computing std
    so the score is independent of the absolute depth value and only
    reflects *variation* — which is what matters for liveness.

    Score thresholds (empirically tuned):
        normalised std < 0.05  → almost certainly flat  → 0.1
        normalised std < 0.10  → ambiguous              → 0.5
        normalised std >= 0.10 → good 3-D structure     → scales to 1.0
    """
    img = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
    img = cv2.resize(img, (518, 518))
    img = img.astype(np.float32) / 255.0
    img = np.transpose(img, (2, 0, 1))
    img = np.expand_dims(img, axis=0)

    sess = _get_session()
    input_name = sess.get_inputs()[0].name
    depth = sess.run(None, {input_name: img})[0].squeeze()   # (H, W)

    # Normalise to [0, 1] so std is scale-independent
    d_min, d_max = float(depth.min()), float(depth.max())
    if d_max - d_min < 1e-6:
        norm_std = 0.0
    else:
        depth_norm = (depth - d_min) / (d_max - d_min)
        norm_std = float(np.std(depth_norm))

    if norm_std < 0.05:
        score = 0.1
    elif norm_std < 0.10:
        score = 0.5
    else:
        score = min(norm_std * 8.0, 1.0)   # 0.10 → 0.8, 0.125 → 1.0

    print(f"[DEPTH] norm_std={norm_std:.4f} -> score={score:.2f}")
    return score