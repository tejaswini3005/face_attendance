# File: spoof_pipeline.py
from ...services.liveness_silentface import SilentFaceLiveness
from .depth_check import check_depth
from .screen_check import detect_screen_artifacts
import cv2, os

_liveness = SilentFaceLiveness()

# Lower this significantly — SilentFace is correct. Any conf > 0.50 means it's fairly sure.
SF_HARD_REJECT_CONF = 0.50   # was 0.85 — that was the main bug

# Raise this — only skip secondary checks when SilentFace is very confident it's live
SF_HARD_ACCEPT_CONF = 0.90   # was 0.95 (minor, but safer)

FINAL_SCORE_THRESHOLD = 0.55  # slightly raised from 0.50


def verify_real_face(full_image_bgr, bbox_x1y1x2y2, face_crop_bgr=None, debug_id=None):
    results = {}

    is_live, conf = _liveness.check_liveness(full_image_bgr, bbox_x1y1x2y2)
    results["silentface_conf"]  = round(conf, 4)
    results["silentface_label"] = "live" if is_live else "spoof"

    # ── Tier 1: hard reject ───────────────────────────────────────────────
    # FIXED: threshold lowered from 0.85 → 0.50.
    # SilentFace's conf is normalised to [0, 1]. 0.50 = model thinks spoof
    # more than it thinks live. Trust it.
    if not is_live and conf >= SF_HARD_REJECT_CONF:
        results["depth"]  = "skipped"
        results["screen"] = "skipped"
        results["final"]  = 0.0
        results["reason"] = f"SilentFace hard-reject (spoof conf={conf:.3f})"
        print(f"[PIPELINE] ❌ HARD REJECT — spoof conf={conf:.3f}")
        return False, results

    # Safety crop fallback
    if face_crop_bgr is None:
        x1, y1, x2, y2 = map(int, bbox_x1y1x2y2)
        h, w = full_image_bgr.shape[:2]
        face_crop_bgr = full_image_bgr[max(0,y1):min(h,y2), max(0,x1):min(w,x2)]

    if debug_id:
        cv2.imwrite(f"/tmp/spoof_face_{debug_id}.jpg", face_crop_bgr)
        print(f"[DEBUG] Spoof check using face crop saved to /tmp/spoof_face_{debug_id}.jpg")

    depth_score  = check_depth(face_crop_bgr)
    screen_score = detect_screen_artifacts(face_crop_bgr)
    results["depth"]  = round(depth_score,  4)
    results["screen"] = round(screen_score, 4)

    # ── Tier 2: SilentFace says spoof but conf < 0.50 (uncertain) ────────
    # NEW: secondary checks must BOTH be strongly positive to override a
    # low-confidence spoof call. If either is weak, reject.
    if not is_live:
        if depth_score >= 0.80 and screen_score >= 0.75:
            print(f"[PIPELINE] ⚠️ SilentFace uncertain spoof (conf={conf:.3f}), "
                  f"secondary checks override (depth={depth_score:.2f}, screen={screen_score:.2f})")
            # Fall through to weighted fusion below, but with a stricter threshold
            override_mode = True
        else:
            results["final"]  = 0.0
            results["reason"] = (
                f"SilentFace says spoof (conf={conf:.3f}), "
                f"secondary checks insufficient to override "
                f"(depth={depth_score:.2f}, screen={screen_score:.2f})"
            )
            print(f"[PIPELINE] ❌ REJECT — {results['reason']}")
            return False, results
    else:
        override_mode = False

    # ── Tier 3: SilentFace says live — weighted fusion ────────────────────
    if is_live and conf >= SF_HARD_ACCEPT_CONF:
        sf_w, d_w, sc_w = 0.80, 0.12, 0.08
    elif override_mode:
        # SilentFace was uncertain spoof but secondaries disagreed — be stricter
        sf_w, d_w, sc_w = 0.40, 0.35, 0.25
    else:
        sf_w, d_w, sc_w = 0.60, 0.25, 0.15

    sf_score = conf if is_live else conf * 0.35
    results["silentface"] = round(sf_score, 4)

    final_score = sf_score * sf_w + depth_score * d_w + screen_score * sc_w
    results["final"] = round(final_score, 4)

    # Stricter threshold when secondary checks overrode a spoof call
    threshold = 0.65 if override_mode else FINAL_SCORE_THRESHOLD

    if final_score >= threshold:
        return True, results
    else:
        results["reason"] = "Failed weighted fusion"
        return False, results