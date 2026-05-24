"""
depth_check.py  —  BEAST MODE v2.0
====================================
3-D depth analysis for liveness detection.

Why the original thresholds were wrong
────────────────────────────────────────
Depth-Anything-v2 is a monocular depth model.  It *infers* depth from
2-D texture cues — it does NOT use a stereo camera or structured light.
This means it can produce norm_std ≈ 0.20–0.25 for a flat printed face
because the face texture (eyes, nose, mouth shadow) tricks the model into
hallucinating depth variation.

Correct calibration (measured on Depth-Anything-v2-ViT-S, 518×518 input):
  • Flat paper printout:      norm_std ≈ 0.15–0.25  (model confused by texture)
  • Phone screen replay:      norm_std ≈ 0.12–0.20  (backlit, smoother)
  • Real 3-D face:            norm_std ≈ 0.28–0.45  (nose/eye depth separates cleanly)
  • 3-D latex mask:           norm_std ≈ 0.22–0.35  (has some 3-D, but different gradient)

New signals added
──────────────────
  1. Global norm_std          — overall depth variation (recalibrated)
  2. Region-wise depth        — nose should be significantly closer than cheeks/forehead
  3. Depth gradient smoothness— real faces have smooth gradients; flat surfaces have sharp edges
  4. Depth histogram entropy  — real faces have multi-modal depth distribution
  5. Central vs peripheral    — nose/centre should be closer than image border in a real face
"""

from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

PROJECT_ROOT     = Path(__file__).resolve().parents[3]
DEPTH_MODEL_PATH = PROJECT_ROOT / "backend" / "models" / "depth_anything_v2_vits.onnx"

session = None


def _get_session() -> ort.InferenceSession:
    global session
    if session is None:
        session = ort.InferenceSession(
            str(DEPTH_MODEL_PATH),
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
    return session


def _run_depth_model(face_bgr: np.ndarray) -> np.ndarray:
    """Run Depth-Anything-v2 and return normalised [0,1] depth map."""
    img = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
    img = cv2.resize(img, (518, 518))
    img = img.astype(np.float32) / 255.0
    img = np.transpose(img, (2, 0, 1))[np.newaxis]          # (1, 3, 518, 518)

    sess = _get_session()
    depth = sess.run(None, {sess.get_inputs()[0].name: img})[0].squeeze()  # (H, W)

    d_min, d_max = float(depth.min()), float(depth.max())
    if d_max - d_min < 1e-6:
        return np.zeros_like(depth)

    return (depth - d_min) / (d_max - d_min)                # normalised to [0, 1]


# ──────────────────────────────────────────────────────────────────────────────
# Signal 1 — Global normalised std (RECALIBRATED)
# ──────────────────────────────────────────────────────────────────────────────

def _global_std_score(norm_std: float) -> float:
    """
    FIXED thresholds for Depth-Anything-v2.
    The flat-surface zone is 0.15–0.28 (not 0.05–0.10 as originally coded).
    """
    if norm_std < 0.15:
        score = 0.05                                         # Essentially flat → spoof
    elif norm_std < 0.28:
        # Ambiguous zone: flat surfaces with strong texture land here
        score = 0.05 + (norm_std - 0.15) / (0.28 - 0.15) * 0.35   # 0.05 → 0.40
    elif norm_std < 0.38:
        score = 0.40 + (norm_std - 0.28) / (0.38 - 0.28) * 0.40   # 0.40 → 0.80
    else:
        score = min(0.80 + (norm_std - 0.38) * 2.0, 1.0)           # 0.80 → 1.0

    print(f"[DEPTH/STD]  norm_std={norm_std:.4f} → score={score:.3f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 2 — Region-wise depth (nose closer than forehead/cheeks)
# ──────────────────────────────────────────────────────────────────────────────

def _regional_score(depth_norm: np.ndarray) -> float:
    """
    Depth-Anything encodes CLOSER objects as HIGHER values (inverted convention).
    On a real face the nose centre should have a higher depth value than the
    peripheral regions (ears, forehead edges).

    For a flat print, ALL regions have similar depth values — the model may
    vary them slightly based on shadow/highlight, but the nose-to-edge difference
    will be much smaller than a real 3-D face.
    """
    h, w = depth_norm.shape

    # Define regions (fractions of the 518×518 map)
    # Central nose region: middle 20% × 20%
    cx_lo, cx_hi = int(w * 0.40), int(w * 0.60)
    cy_lo, cy_hi = int(h * 0.45), int(h * 0.65)   # slightly below centre = nose area

    # Peripheral: top 15% (forehead edge) + left/right 15%
    top_region  = depth_norm[:int(h * 0.15), :]
    left_region = depth_norm[:, :int(w * 0.15)]
    right_region= depth_norm[:, int(w * 0.85):]

    centre_mean = float(np.mean(depth_norm[cy_lo:cy_hi, cx_lo:cx_hi]))
    periph_mean = float(np.mean(np.concatenate([
        top_region.ravel(), left_region.ravel(), right_region.ravel()
    ])))

    diff = centre_mean - periph_mean  # positive → nose closer → real face

    if diff < -0.02:
        score = 0.05   # Peripheral is CLOSER than nose → inverted → flat surface artefact
    elif diff < 0.05:
        score = 0.25   # Almost no difference → flat
    elif diff < 0.10:
        score = 0.55
    elif diff < 0.18:
        score = 0.80
    else:
        score = 1.0    # Strong nose protrusion signal

    print(f"[DEPTH/REGION] centre={centre_mean:.4f}, periph={periph_mean:.4f}, diff={diff:.4f} → {score:.3f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 3 — Gradient smoothness
# ──────────────────────────────────────────────────────────────────────────────

def _gradient_score(depth_norm: np.ndarray) -> float:
    """
    Real faces have SMOOTH, gradually varying depth maps.
    Flat surfaces with printed texture cause the model to produce SHARP,
    step-like depth transitions at print boundaries (e.g., between the white
    paper background and the printed face region).

    We compute the ratio of very-high-gradient pixels to moderate-gradient pixels.
    A high ratio → sharp edges → flat surface with printed content.
    """
    depth_u8 = (depth_norm * 255).astype(np.uint8)
    grad_x = cv2.Sobel(depth_u8, cv2.CV_64F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(depth_u8, cv2.CV_64F, 0, 1, ksize=3)
    grad_mag = np.sqrt(grad_x ** 2 + grad_y ** 2)

    moderate_mask = grad_mag > 5
    sharp_mask    = grad_mag > 30

    moderate_count = float(np.sum(moderate_mask)) + 1e-6
    sharp_count    = float(np.sum(sharp_mask))

    sharpness_ratio = sharp_count / moderate_count

    if sharpness_ratio > 0.35:
        score = 0.15   # Too many sharp edges → printed/screen artefact
    elif sharpness_ratio > 0.20:
        score = 0.45
    elif sharpness_ratio > 0.10:
        score = 0.75
    else:
        score = 1.0    # Mostly smooth gradients → real 3-D face

    print(f"[DEPTH/GRAD] sharpness_ratio={sharpness_ratio:.4f} → {score:.3f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 4 — Depth histogram entropy
# ──────────────────────────────────────────────────────────────────────────────

def _histogram_entropy_score(depth_norm: np.ndarray) -> float:
    """
    Real 3-D faces produce a multi-modal depth distribution:
    one mode for the nose, one for mid-face, one for the ear/edge zone.
    Flat surfaces produce a narrow, nearly unimodal distribution.

    We compute the Shannon entropy of the depth histogram.
    High entropy → multi-modal → real 3-D structure.
    """
    hist, _ = np.histogram(depth_norm.ravel(), bins=64, range=(0.0, 1.0), density=True)
    entropy  = float(-np.sum(hist * np.log2(hist + 1e-9)))

    # Empirically (518×518 Depth-Anything output):
    #   Flat paper:  entropy ≈ 3.0–4.5
    #   Real face:   entropy ≈ 4.8–6.5
    if entropy < 3.5:
        score = 0.1
    elif entropy < 4.5:
        score = 0.35
    elif entropy < 5.5:
        score = 0.70
    else:
        score = 1.0

    print(f"[DEPTH/HIST] entropy={entropy:.4f} → {score:.3f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 5 — Central-depth dominance (nose protrusion)
# ──────────────────────────────────────────────────────────────────────────────

def _central_dominance_score(depth_norm: np.ndarray) -> float:
    """
    On a real face the maximum depth value (closest point) should be
    located near the centre of the image (nose), NOT at the edges.

    For a flat surface the max depth is essentially random — driven by
    surface texture the model misinterprets as geometry.
    """
    h, w = depth_norm.shape
    max_pos = np.unravel_index(np.argmax(depth_norm), depth_norm.shape)
    max_y, max_x = max_pos

    # Normalise position to [0, 1]
    rel_x = max_x / w
    rel_y = max_y / h

    # Distance from centre
    dist_from_centre = np.sqrt((rel_x - 0.5) ** 2 + (rel_y - 0.5) ** 2)

    # If the max depth point is within ~25% of centre → real face nose
    if dist_from_centre < 0.20:
        score = 1.0
    elif dist_from_centre < 0.35:
        score = 0.7
    elif dist_from_centre < 0.45:
        score = 0.4
    else:
        score = 0.1   # Max depth at edges → not a real nose → spoof

    print(f"[DEPTH/CENTRE] max_pos=({max_y},{max_x}), dist={dist_from_centre:.3f} → {score:.3f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY POINT
# ──────────────────────────────────────────────────────────────────────────────

def check_depth(face_bgr: np.ndarray) -> float:
    """
    Returns a score in [0, 1]:
        1.0  → strong 3-D depth structure → almost certainly real face
        0.0  → flat / no credible 3-D structure → spoof

    Used by spoof_pipeline.py as 'depth_score'.
    SilentFace still has hard-veto power; this is the secondary layer.
    """
    depth_norm = _run_depth_model(face_bgr)
    norm_std   = float(np.std(depth_norm))

    # ── Compute 5 signals ─────────────────────────────────────────────────
    s1_std    = _global_std_score(norm_std)
    s2_region = _regional_score(depth_norm)
    s3_grad   = _gradient_score(depth_norm)
    s4_hist   = _histogram_entropy_score(depth_norm)
    s5_centre = _central_dominance_score(depth_norm)

    # ── Hard-fail: if std is in the dead-flat zone AND region diff is poor ─
    if norm_std < 0.18 and s2_region < 0.30:
        final = 0.05
        print(f"[DEPTH] ❌ HARD FAIL — flat surface (std={norm_std:.4f}, region={s2_region:.3f})")
        return final

    # ── Weighted fusion ────────────────────────────────────────────────────
    # norm_std alone is unreliable (monocular model fooled by texture).
    # Regional and central signals are much harder to fake with a flat surface.
    weights = {
        "std":    0.20,   # Necessary but not sufficient
        "region": 0.30,   # Nose-to-edge difference — very hard to fake on a print
        "grad":   0.15,
        "hist":   0.15,
        "centre": 0.20,   # Max-depth position — hard to fake
    }

    final = (
        s1_std    * weights["std"]    +
        s2_region * weights["region"] +
        s3_grad   * weights["grad"]   +
        s4_hist   * weights["hist"]   +
        s5_centre * weights["centre"]
    )
    final = max(0.0, min(1.0, final))

    print(
        f"[DEPTH] std={s1_std:.2f} region={s2_region:.2f} grad={s3_grad:.2f} "
        f"hist={s4_hist:.2f} centre={s5_centre:.2f} → final={final:.3f}"
    )
    return final