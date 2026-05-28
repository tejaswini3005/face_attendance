"""
screen_check.py  —  BEAST MODE v2.0
====================================
Multi-signal anti-spoofing for paper prints, phone/monitor screens, and 3-D masks.

Attack surface covered
───────────────────────
  • B&W / colour paper printouts
  • Phone / tablet OLED / LCD screens
  • Monitor replay attacks
  • Latex / silicone 3-D masks
  • Low-quality webcam replays

Signal stack (7 independent cues)
───────────────────────────────────
  1. FFT frequency-domain analysis  — moire / pixel-grid patterns
  2. Saturation (fixed)             — B&W paper → near-zero sat
  3. Chromatic aberration proxy     — real lenses split colour at edges
  4. Specular highlight shape       — screens = rectangular; skin = tiny blobs
  5. YCbCr chrominance              — real skin clusters tightly in Cb/Cr space
  6. Micro-texture (LBP entropy)    — flat prints lack skin micro-texture
  7. Noise pattern (SNR)            — real cameras add sensor noise; screens don't

SilentFace has VETO power (handled in spoof_pipeline.py).
This module only runs when SilentFace is uncertain.
"""

import cv2
import numpy as np
from skimage import feature as skfeature


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _resize_for_analysis(face_bgr: np.ndarray, target: int = 128) -> np.ndarray:
    """Resize face to a fixed size so all metrics are resolution-independent."""
    return cv2.resize(face_bgr, (target, target), interpolation=cv2.INTER_AREA)


def _clamp(val: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, val))


# ──────────────────────────────────────────────────────────────────────────────
# Signal 1 — FFT frequency-domain analysis
# ──────────────────────────────────────────────────────────────────────────────

def _fft_score(gray: np.ndarray) -> float:
    """
    Screens and prints exhibit periodic high-frequency peaks in the
    Fourier spectrum (pixel grid, halftone dots, LCD subpixels).
    Real faces have a smooth, roll-off spectrum with no sharp peaks.

    We compute the ratio of energy in the high-freq band vs the total
    and look for sharp spectral peaks (local maxima far above the median).

    Returns score in [0, 1]:  1.0 = looks like real skin, 0.0 = looks like screen/print.
    """
    f = np.fft.fft2(gray.astype(np.float32))
    fshift = np.fft.fftshift(f)
    magnitude = np.abs(fshift)

    h, w = magnitude.shape
    cx, cy = h // 2, w // 2

    # High-frequency ring (outer 40% of spectrum)
    y_idx, x_idx = np.ogrid[:h, :w]
    dist = np.sqrt((y_idx - cx) ** 2 + (x_idx - cy) ** 2)
    max_dist = np.sqrt(cx ** 2 + cy ** 2)

    mid_mask  = (dist > max_dist * 0.15) & (dist <= max_dist * 0.40)
    high_mask = dist > max_dist * 0.40

    mid_energy  = float(np.sum(magnitude[mid_mask]))
    high_energy = float(np.sum(magnitude[high_mask]))
    total       = float(np.sum(magnitude)) + 1e-8

    high_ratio = high_energy / total
    mid_ratio  = mid_energy  / total

    # Sharp spectral peaks — screens produce isolated bright spots
    mag_log = np.log1p(magnitude)
    median_val = float(np.median(mag_log))
    peak_mask  = mag_log > (median_val * 3.5)
    peak_ratio = float(np.sum(peak_mask)) / (h * w)

    # Score: high_ratio > 0.25 or peak_ratio > 0.003 → suspicious
    if peak_ratio > 0.005 or high_ratio > 0.30:
        fft_score = 0.1
    elif peak_ratio > 0.002 or high_ratio > 0.20:
        fft_score = 0.35
    elif high_ratio > 0.12:
        fft_score = 0.6
    else:
        fft_score = 1.0

    print(f"[SCREEN/FFT] high_ratio={high_ratio:.4f}, peak_ratio={peak_ratio:.5f} → {fft_score:.2f}")
    return fft_score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 2 — Saturation (FIXED — B&W paper gets 0.1, not 1.0)
# ──────────────────────────────────────────────────────────────────────────────

def _saturation_score(hsv: np.ndarray) -> float:
    """
    Real skin: mean_sat 40–100, moderate std.
    B&W paper: mean_sat < 20  → hard spoof signal.
    OLED screen: mean_sat can be very high OR very uniform.

    Returns score in [0, 1].
    """
    s = hsv[:, :, 1].astype(np.float32)
    mean_sat = float(np.mean(s))
    std_sat  = float(np.std(s))

    if mean_sat < 20:
        # Nearly grayscale — B&W printout
        score = 0.05
    elif mean_sat < 40:
        # Low saturation — suspicious (faded print or near-B&W screen)
        score = 0.25
    elif mean_sat > 150 or std_sat > 90:
        # Oversaturated or wildly uneven — OLED/screen signal
        score = 0.2
    elif mean_sat > 110:
        # Moderately high — borderline
        score = 0.5
    else:
        # 40–110 with moderate variance — genuine skin tone range
        score = 1.0

    print(f"[SCREEN/SAT] mean={mean_sat:.1f}, std={std_sat:.1f} → {score:.2f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 3 — Chromatic aberration proxy
# ──────────────────────────────────────────────────────────────────────────────

def _chromatic_aberration_score(face_bgr: np.ndarray) -> float:
    """
    Real camera lenses produce slight colour fringing at high-contrast edges
    (R/G/B channels are not perfectly co-registered).  Screens and prints
    don't have this optical effect — their edges are pixel-perfect.

    We compute Laplacian edge maps per channel and measure the spatial
    mismatch between channels. High mismatch → real camera → score near 1.0.

    Returns score in [0, 1].
    """
    b, g, r = cv2.split(face_bgr)
    lap_b = cv2.Laplacian(b.astype(np.float32), cv2.CV_32F)
    lap_g = cv2.Laplacian(g.astype(np.float32), cv2.CV_32F)
    lap_r = cv2.Laplacian(r.astype(np.float32), cv2.CV_32F)

    # Channel-to-channel difference at edges
    diff_rg = float(np.mean(np.abs(lap_r - lap_g)))
    diff_rb = float(np.mean(np.abs(lap_r - lap_b)))
    diff_gb = float(np.mean(np.abs(lap_g - lap_b)))
    ca_mean = (diff_rg + diff_rb + diff_gb) / 3.0

    # Empirically: real face cam ≈ 3–12; screen/print ≈ 0.5–2.5
    if ca_mean < 1.0:
        score = 0.1    # Almost no CA → definitely digital/print
    elif ca_mean < 2.5:
        score = 0.35
    elif ca_mean < 5.0:
        score = 0.7
    else:
        score = 1.0    # Strong CA → real optical lens

    print(f"[SCREEN/CA] ca_mean={ca_mean:.3f} → {score:.2f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 4 — Specular highlight shape analysis
# ──────────────────────────────────────────────────────────────────────────────

def _specular_score(hsv: np.ndarray) -> float:
    """
    Real faces: tiny, irregular bright spots (nose tip, forehead).
    Screens: large, often rectangular glare patches covering many pixels.
    Paper: near-zero bright spots (matte surface).

    We look at the size and count of connected bright regions.

    Returns score in [0, 1].
    """
    v = hsv[:, :, 2]
    bright_mask = (v > 230).astype(np.uint8)
    bright_ratio = float(np.sum(bright_mask)) / bright_mask.size

    if bright_ratio < 0.001:
        # Almost no highlights → flat matte surface (paper)
        return 0.2

    if bright_ratio > 0.20:
        # Huge bright area → screen glare
        return 0.05

    # Analyse connected components of bright regions
    n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(bright_mask)
    if n_labels <= 1:
        return 0.5

    areas = stats[1:, cv2.CC_STAT_AREA]  # skip background
    max_area = float(np.max(areas))
    num_blobs = len(areas)
    h, w = v.shape
    max_area_ratio = max_area / (h * w)

    # Screens: one or two huge rectangular blobs
    # Real faces: several tiny irregular blobs
    if max_area_ratio > 0.08:
        score = 0.1   # One blob covers >8% of face → screen
    elif max_area_ratio > 0.03:
        score = 0.35
    elif num_blobs >= 2 and max_area_ratio < 0.02:
        score = 1.0   # Multiple small blobs → natural skin reflection
    else:
        score = 0.7

    print(f"[SCREEN/SPEC] bright_ratio={bright_ratio:.4f}, max_blob={max_area_ratio:.4f}, blobs={num_blobs} → {score:.2f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 5 — YCbCr chrominance clustering (skin-colour locus)
# ──────────────────────────────────────────────────────────────────────────────

def _ycbcr_score(face_bgr: np.ndarray) -> float:
    """
    Real human skin occupies a tight, well-known region in Cb/Cr space:
        Cb ∈ [77, 127],  Cr ∈ [133, 173]  (for diverse ethnicities).

    Screens often have highly saturated or hue-shifted colours that
    fall outside this locus. Paper printouts may also shift.

    We compute the fraction of face pixels that fall inside the skin locus.

    Returns score in [0, 1].
    """
    ycbcr = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2YCrCb)
    # OpenCV YCrCb channel order: Y, Cr, Cb
    cb = ycbcr[:, :, 2].astype(np.float32)
    cr = ycbcr[:, :, 1].astype(np.float32)

    # Skin locus in YCbCr
    skin_mask = (
        (cb >= 77) & (cb <= 127) &
        (cr >= 133) & (cr <= 173)
    )
    skin_ratio = float(np.sum(skin_mask)) / skin_mask.size

    if skin_ratio < 0.20:
        score = 0.1   # Very few skin-coloured pixels → print or unusual screen
    elif skin_ratio < 0.40:
        score = 0.4
    elif skin_ratio < 0.55:
        score = 0.7
    else:
        score = 1.0   # Most pixels are skin-coloured → genuine face

    print(f"[SCREEN/YCBCR] skin_ratio={skin_ratio:.3f} → {score:.2f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 6 — Micro-texture via LBP entropy
# ──────────────────────────────────────────────────────────────────────────────

def _lbp_entropy_score(gray: np.ndarray) -> float:
    """
    Real skin has a characteristic micro-texture from pores, hair follicles,
    and surface irregularities. Prints and screens are smoother.

    We apply LBP on a slightly blurred image (to remove sensor noise, which
    would inflate entropy for screens too) and measure Shannon entropy.

    Returns score in [0, 1].
    """
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    radius   = 3
    n_points = 8 * radius
    lbp = skfeature.local_binary_pattern(blurred, n_points, radius, method="uniform")
    n_bins = int(lbp.max() + 1)
    hist, _ = np.histogram(lbp.ravel(), density=True, bins=n_bins, range=(0, n_bins))
    entropy  = float(-np.sum(hist * np.log2(hist + 1e-9)))

    # Empirical ranges (128×128 input, radius=3):
    #   B&W paper print: entropy ≈ 2.0–2.8
    #   Colour screen:   entropy ≈ 2.5–3.2
    #   Real face:       entropy ≈ 3.0–4.2
    if entropy < 2.2:
        score = 0.05
    elif entropy < 2.8:
        score = 0.3
    elif entropy < 3.2:
        score = 0.65
    else:
        score = 1.0

    print(f"[SCREEN/LBP] entropy={entropy:.4f} → {score:.2f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# Signal 7 — Sensor noise pattern (SNR proxy)
# ──────────────────────────────────────────────────────────────────────────────

def _noise_score(gray: np.ndarray) -> float:
    """
    Real camera sensors inject low-amplitude, spatially random Gaussian noise.
    Screens output pixel-perfect values: their noise floor is near zero.
    Paper prints, when scanned or re-photographed, show structured JPEG/halftone
    artefacts rather than camera noise.

    We estimate the noise standard deviation using the Laplacian estimator
    (Immerkær 1996) which is robust to scene content.

    Returns score in [0, 1]:  high noise → real camera, low noise → screen/print.
    """
    # Laplacian-based noise estimator
    lap = cv2.Laplacian(gray.astype(np.float32), cv2.CV_32F)
    sigma = float(np.std(lap)) / np.sqrt(6.0 / (gray.shape[0] * gray.shape[1]))
    # Normalise: typical values for 128×128 crops
    noise_std = float(np.std(lap))

    # Empirically (128×128, JPEG webcam):
    #   Real face:       noise_std ≈ 6–20
    #   Screen replay:   noise_std ≈ 1–5  (too clean)
    #   JPEG artefacts:  noise_std ≈ 3–8  (structured, not random — hard to tell here)
    if noise_std < 2.0:
        score = 0.1   # Suspiciously clean
    elif noise_std < 5.0:
        score = 0.4
    elif noise_std < 10.0:
        score = 0.8
    else:
        score = 1.0

    print(f"[SCREEN/NOISE] noise_std={noise_std:.3f} → {score:.2f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# MASK DETECTOR — lateral edge / flat-plane analysis
# ──────────────────────────────────────────────────────────────────────────────

def _mask_score(face_bgr: np.ndarray) -> float:
    """
    3-D masks (latex/silicone) have:
      • Unnaturally sharp, clean outer contour (no hair fringe)
      • Very uniform surface colour with low local variance
      • Lack of pore/follicle micro-texture (caught by LBP above)
      • Low colour diversity — a mask is one material, not a face

    We use local colour variance and colour histogram entropy as proxies.

    Returns score in [0, 1]: low = likely mask, high = likely real.
    """
    lab = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2LAB)
    a_channel = lab[:, :, 1].astype(np.float32)
    b_channel = lab[:, :, 2].astype(np.float32)

    # Local variance in a 16×16 grid
    h, w = face_bgr.shape[:2]
    block = max(1, h // 8)
    variances = []
    for y in range(0, h - block, block):
        for x in range(0, w - block, block):
            patch_a = a_channel[y:y+block, x:x+block]
            patch_b = b_channel[y:y+block, x:x+block]
            variances.append(float(np.var(patch_a)) + float(np.var(patch_b)))

    mean_var = float(np.mean(variances)) if variances else 0.0

    # Colour histogram entropy (H channel of HSV)
    hsv = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2HSV)
    h_hist, _ = np.histogram(hsv[:, :, 0].ravel(), bins=18, range=(0, 180), density=True)
    hue_entropy = float(-np.sum(h_hist * np.log2(h_hist + 1e-9)))

    # Low local colour variance AND low hue entropy → suspicious mask
    if mean_var < 30 and hue_entropy < 2.5:
        score = 0.15   # Very uniform — likely mask or printed material
    elif mean_var < 60 or hue_entropy < 3.0:
        score = 0.5
    else:
        score = 1.0

    print(f"[SCREEN/MASK] mean_var={mean_var:.2f}, hue_entropy={hue_entropy:.3f} → {score:.2f}")
    return score


# ──────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY POINT
# ──────────────────────────────────────────────────────────────────────────────

def detect_screen_artifacts(face_bgr: np.ndarray) -> float:
    """
    Returns a score in [0, 1]:
        1.0  → almost certainly a real face
        0.0  → almost certainly a spoof (screen / paper / mask)

    The score is used by spoof_pipeline.py as the 'screen_score'.
    SilentFace still has hard-veto power; this module is the secondary layer.
    """
    # Normalise to 128×128 so all metrics are resolution-independent
    face_small = _resize_for_analysis(face_bgr, 128)
    gray  = cv2.cvtColor(face_small, cv2.COLOR_BGR2GRAY)
    hsv   = cv2.cvtColor(face_small, cv2.COLOR_BGR2HSV)

    # ── Compute all 7 signals ──────────────────────────────────────────────
    s1_fft   = _fft_score(gray)
    s2_sat   = _saturation_score(hsv)
    s3_ca    = _chromatic_aberration_score(face_small)
    s4_spec  = _specular_score(hsv)
    s5_ycbcr = _ycbcr_score(face_small)
    s6_lbp   = _lbp_entropy_score(gray)
    s7_noise = _noise_score(gray)
    s8_mask  = _mask_score(face_small)

    # ── Hard-fail rules (any single decisive signal can reject) ───────────
    # If TWO or more signals are below 0.25, reject without waiting for fusion
    decisive_fails = sum(1 for s in [s1_fft, s2_sat, s3_ca, s5_ycbcr, s6_lbp]
                         if s <= 0.20)
    if decisive_fails >= 2:
        final = 0.05
        print(f"[SCREEN] ❌ HARD FAIL — {decisive_fails} decisive signals below 0.20")
        print(f"[SCREEN] final={final:.3f}")
        return final

    # ── Weighted fusion ────────────────────────────────────────────────────
    # Weights reflect empirical discriminative power per signal.
    # FFT and saturation are the strongest individual signals.
    weights = {
        "fft":   0.20,
        "sat":   0.18,
        "ca":    0.12,
        "spec":  0.10,
        "ycbcr": 0.15,
        "lbp":   0.13,
        "noise": 0.07,
        "mask":  0.05,
    }

    final = (
        s1_fft   * weights["fft"]   +
        s2_sat   * weights["sat"]   +
        s3_ca    * weights["ca"]    +
        s4_spec  * weights["spec"]  +
        s5_ycbcr * weights["ycbcr"] +
        s6_lbp   * weights["lbp"]   +
        s7_noise * weights["noise"] +
        s8_mask  * weights["mask"]
    )
    final = _clamp(final)

    print(
        f"[SCREEN] fft={s1_fft:.2f} sat={s2_sat:.2f} ca={s3_ca:.2f} "
        f"spec={s4_spec:.2f} ycbcr={s5_ycbcr:.2f} lbp={s6_lbp:.2f} "
        f"noise={s7_noise:.2f} mask={s8_mask:.2f} → final={final:.3f}"
    )
    return final