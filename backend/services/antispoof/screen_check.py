import cv2
import numpy as np


def detect_screen_artifacts(face_bgr):
    """
    Detect whether the face crop is from a screen (phone/monitor/print).

    Signals used:
    1. High-frequency energy via Laplacian — screens and prints have
       characteristic aliasing / moire patterns.
    2. HSV saturation histogram — screens boost saturation unnaturally.
    3. Reflection / glare detection — bright saturated hotspots are
       characteristic of screens under ambient light.

    Returns a score in [0, 1] where 1.0 = almost certainly real camera
    and 0.0 = almost certainly a screen/printout.
    """
    gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape

    # ── 1. Laplacian high-frequency energy ─────────────────────────────────
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    hf_energy = float(np.mean(np.abs(lap)))

    # Screens tend to have structured high-frequency patterns (pixel grid,
    # moire). Real skin has smoother gradients.
    # Empirically: phone screen ≈ 90-130, real face ≈ 40-80.
    # We score LOW energy as more real (smooth skin), high as suspicious.
    if hf_energy > 100:
        hf_score = 0.2
    elif hf_energy > 70:
        hf_score = 0.5
    else:
        hf_score = 1.0

    # ── 2. Saturation analysis ─────────────────────────────────────────────
    hsv = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 2]  # use V channel for glare, S for saturation
    s_channel = hsv[:, :, 1].astype(np.float32)
    mean_sat = float(np.mean(s_channel))
    std_sat = float(np.std(s_channel))

    # Real skin: moderate, uneven saturation.
    # Screens: high mean sat OR very uniform sat (OLED) OR very high variance.
    if mean_sat > 120 or std_sat > 80:
        sat_score = 0.3
    elif mean_sat > 80:
        sat_score = 0.6
    else:
        sat_score = 1.0

    # ── 3. Glare / specular highlight detection ────────────────────────────
    # Screens under room lighting produce large bright saturated patches.
    # Real faces have small specular highlights on nose/forehead only.
    v_channel = hsv[:, :, 2].astype(np.float32)
    bright_mask = v_channel > 220
    bright_ratio = float(np.sum(bright_mask)) / (h * w)

    if bright_ratio > 0.15:       # >15% of face is blown-out bright → screen glare
        glare_score = 0.1
    elif bright_ratio > 0.05:
        glare_score = 0.5
    else:
        glare_score = 1.0

    # ── Fusion ─────────────────────────────────────────────────────────────
    final = hf_score * 0.4 + sat_score * 0.3 + glare_score * 0.3

    print(
        f"[SCREEN] hf_energy={hf_energy:.1f}(score={hf_score:.2f}) "
        f"sat={mean_sat:.1f}±{std_sat:.1f}(score={sat_score:.2f}) "
        f"glare_ratio={bright_ratio:.3f}(score={glare_score:.2f}) "
        f"-> final={final:.2f}"
    )
    return final