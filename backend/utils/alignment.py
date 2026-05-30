import cv2
import numpy as np

# ---------------------------------------------------------------------------
# MediaPipe is initialized once as a module-level singleton to avoid
# re-creating the EGL/GPU context on every request (which is slow and leaky).
# ---------------------------------------------------------------------------
try:
    from mediapipe import solutions as mp_solutions
    _face_mesh = mp_solutions.face_mesh.FaceMesh(
        static_image_mode=True,
        max_num_faces=1,
        refine_landmarks=True,
        min_detection_confidence=0.5
    )
    _mediapipe_available = True
except Exception as e:
    print(f"[WARN] MediaPipe unavailable: {e}")
    _face_mesh = None
    _mediapipe_available = False


# ---------------------------------------------------------------------------
# Original 5-point affine reference (used by CVLFace recognizer)
# ---------------------------------------------------------------------------
REFERENCE_POINTS = np.array([
    [30.2946, 51.6963],
    [65.5318, 51.6963],
    [48.0252, 71.7366],
    [33.5493, 92.3655],
    [62.7299, 92.3655]
], dtype=np.float32)


def align_face(face_image, landmarks_5pts):
    """Legacy 5-point affine alignment (used by CVLFace recognizer)."""
    if landmarks_5pts is None or len(landmarks_5pts) != 5:
        return cv2.resize(face_image, (112, 112))
    tform = cv2.estimateAffinePartial2D(landmarks_5pts, REFERENCE_POINTS, method=cv2.LMEDS)[0]
    if tform is None:
        return cv2.resize(face_image, (112, 112))
    return cv2.warpAffine(face_image, tform, (112, 112))


# ---------------------------------------------------------------------------
# MediaPipe landmark extraction  (reuses the singleton)
# ---------------------------------------------------------------------------

def get_face_landmarks(image_bgr):
    """
    Returns a dict with pixel-coordinate landmarks, or None if not found.
    Keys: left_eye, right_eye, nose, mouth_left, mouth_right
    """
    if not _mediapipe_available or _face_mesh is None:
        return None

    image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    results = _face_mesh.process(image_rgb)

    if not results.multi_face_landmarks:
        return None

    lm = results.multi_face_landmarks[0].landmark
    h, w = image_bgr.shape[:2]

    return {
        "left_eye":    np.array([lm[468].x * w, lm[468].y * h], dtype=np.float32),
        "right_eye":   np.array([lm[473].x * w, lm[473].y * h], dtype=np.float32),
        "nose":        np.array([lm[4].x   * w, lm[4].y   * h], dtype=np.float32),
        "mouth_left":  np.array([lm[61].x  * w, lm[61].y  * h], dtype=np.float32),
        "mouth_right": np.array([lm[291].x * w, lm[291].y * h], dtype=np.float32),
    }


# ---------------------------------------------------------------------------
# Landmark-guided face crop
# ---------------------------------------------------------------------------

def crop_face_with_landmarks(image_bgr, landmarks, out_size=224):
    """
    Crop face region from *image_bgr* guided by MediaPipe landmarks.
    Returns a square BGR crop of size (out_size, out_size), or None.
    """
    h, w = image_bgr.shape[:2]

    xs = np.array([v[0] for v in landmarks.values()])
    ys = np.array([v[1] for v in landmarks.values()])

    face_w = xs.max() - xs.min()
    face_h = ys.max() - ys.min()

    x1 = max(int(xs.min() - 0.4 * face_w), 0)
    y1 = max(int(ys.min() - 0.6 * face_h), 0)
    x2 = min(int(xs.max() + 0.4 * face_w), w - 1)
    y2 = min(int(ys.max() + 1.0 * face_h), h - 1)

    face = image_bgr[y1:y2, x1:x2]
    if face.size == 0:
        return None

    return cv2.resize(face, (out_size, out_size))


def crop_face_with_landmarks_with_origin(image_bgr, landmarks, out_size=224):
    """
    Crop face region from *image_bgr* guided by landmarks and return the crop
    together with its top-left origin in the original image coordinates.
    """
    h, w = image_bgr.shape[:2]

    xs = np.array([v[0] for v in landmarks.values()])
    ys = np.array([v[1] for v in landmarks.values()])

    face_w = xs.max() - xs.min()
    face_h = ys.max() - ys.min()

    x1 = max(int(xs.min() - 0.4 * face_w), 0)
    y1 = max(int(ys.min() - 0.6 * face_h), 0)
    x2 = min(int(xs.max() + 0.4 * face_w), w - 1)
    y2 = min(int(ys.max() + 1.0 * face_h), h - 1)

    face = image_bgr[y1:y2, x1:x2]
    if face.size == 0:
        return None, (x1, y1)

    return cv2.resize(face, (out_size, out_size)), (x1, y1)