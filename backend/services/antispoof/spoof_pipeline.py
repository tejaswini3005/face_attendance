# File: spoof_pipeline.py
from ...services.liveness_silentface import SilentFaceLiveness
from .depth_check import check_depth
from .screen_check import detect_screen_artifacts

_liveness = SilentFaceLiveness()

# SilentFace confidence above which its spoof verdict is final (no override).
SF_HARD_REJECT_CONF  = 0.60
# SilentFace confidence above which its live verdict is trusted (skip secondary checks).
SF_HARD_ACCEPT_CONF  = 0.80
# Weighted fusion threshold for the uncertain band.
FINAL_SCORE_THRESHOLD = 0.50


def verify_real_face(face_crop_bgr):
    """
    Three-tier anti-spoof decision:

    Tier 1 — Hard reject: SilentFace says SPOOF with conf ≥ 0.60
              → reject immediately, no other checks run.

    Tier 2 — Hard accept: SilentFace says LIVE with conf ≥ 0.80
              → still run depth + screen checks as a sanity validation.

    Tier 3 — Uncertain band:
              Weighted fusion combining Deep Liveness (SilentFace), 
              Hardware Screen Detection, and 3D Depth variation.
    """
    results = {}

    is_live, conf = _liveness.check_liveness(face_crop_bgr)
    results["silentface_conf"]  = round(conf, 4)
    results["silentface_label"] = "live" if is_live else "spoof"

    # ── Tier 1: hard reject ────────────────────────────────────────────────
    if not is_live and conf >= SF_HARD_REJECT_CONF:
        results["depth"]  = "skipped"
        results["screen"] = "skipped"
        results["final"]  = 0.0
        results["reason"] = f"SilentFace hard-reject (spoof conf={conf:.3f})"
        print(f"[PIPELINE] ❌ HARD REJECT — spoof conf={conf:.3f}")
        return False, results

    # ── Run secondary checks ───────────────────────────────────────────────
    depth_score   = check_depth(face_crop_bgr)
    screen_score  = detect_screen_artifacts(face_crop_bgr)

    results["depth"]   = round(depth_score,  4)
    results["screen"]  = round(screen_score, 4)

    # ── Tier 2 & 3 Weights ─────────────────────────────────────────────────
    if is_live and conf >= SF_HARD_ACCEPT_CONF:
        sf_w, phys_w, sc_w = 0.80, 0.12, 0.08
    else:
        sf_w, phys_w, sc_w = 0.60, 0.25, 0.15

    sf_score = conf if is_live else 0.0
    results["silentface"] = round(sf_score, 4)

    # Calculate final score using raw depth (relying on Depth-Anything-v2)
    final_score = sf_score * sf_w + depth_score * phys_w + screen_score * sc_w
    results["final"] = round(final_score, 4)

    is_real = final_score >= FINAL_SCORE_THRESHOLD
    verdict = "✅ PASS" if is_real else "❌ FAIL"
    
    print(f"[PIPELINE] {verdict} — SF={sf_score:.3f}({sf_w}) "
          f"PHYS={depth_score:.3f}({phys_w}) SC={screen_score:.3f}({sc_w}) "
          f"→ final={final_score:.3f}")

    if not is_real:
        results["reason"] = "Failed weighted fusion (likely a physical spoof or screen)"

    return is_real, results