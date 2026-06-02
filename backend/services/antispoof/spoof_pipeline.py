# File: spoof_pipeline.py
from ...services.liveness_silentface import SilentFaceLiveness
from .depth_check import check_depth
from .screen_check import detect_screen_artifacts
import cv2, os

_liveness = SilentFaceLiveness()

# SilentFace is miscalibrated on many webcams — it outputs near-100% spoof
# confidence on real faces depending on lighting/angle. We treat it as one
# soft vote rather than a hard gatekeeper. Screen + depth carry the real load.
FINAL_SCORE_THRESHOLD = 0.45


def verify_real_face(full_image_bgr, bbox_x1y1x2y2, face_crop_bgr=None, debug_id=None):
    results = {}

    is_live, conf = _liveness.check_liveness(full_image_bgr, bbox_x1y1x2y2)
    results["silentface_conf"]  = round(conf, 4)
    results["silentface_label"] = "live" if is_live else "spoof"

    # Safety crop fallback
    if face_crop_bgr is None:
        x1, y1, x2, y2 = map(int, bbox_x1y1x2y2)
        h, w = full_image_bgr.shape[:2]
        face_crop_bgr = full_image_bgr[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]

    depth_score  = check_depth(face_crop_bgr)
    screen_score = detect_screen_artifacts(face_crop_bgr)
    results["depth"]  = round(depth_score,  4)
    results["screen"] = round(screen_score, 4)

    # SilentFace as a soft signal: live→conf, spoof→(1-conf) so both map to [0,1]
    # Cap its influence at 0.25 weight — secondary checks dominate
    sf_score = conf if is_live else (1.0 - conf)
    results["silentface"] = round(sf_score, 4)

    # Weighted fusion: screen + depth are the reliable signals for webcam input
    final_score = sf_score * 0.20 + depth_score * 0.35 + screen_score * 0.45
    results["final"] = round(final_score, 4)

    print(f"[PIPELINE] screen={screen_score:.3f} depth={depth_score:.3f} sf={sf_score:.3f} "
          f"(raw_conf={conf:.3f}, live={is_live}) "
          f"→ final={final_score:.3f} threshold={FINAL_SCORE_THRESHOLD}")

    if final_score >= FINAL_SCORE_THRESHOLD:
        return True, results

    results["reason"] = f"Failed: screen={screen_score:.3f} depth={depth_score:.3f} sf={sf_score:.3f} final={final_score:.3f}"
    print(f"[PIPELINE] ❌ REJECT — {results['reason']}")
    return False, results
