# File: spoof_pipeline.py
from ...services.liveness_silentface import SilentFaceLiveness
from .screen_check import detect_screen_artifacts

_liveness = SilentFaceLiveness()

FINAL_SCORE_THRESHOLD = 0.38


def verify_real_face(full_image_bgr, bbox_x1y1x2y2, face_crop_bgr=None, debug_id=None):
    results = {}

    is_live, conf = _liveness.check_liveness(full_image_bgr, bbox_x1y1x2y2)
    results["silentface_conf"]  = round(conf, 4)
    results["silentface_label"] = "live" if is_live else "spoof"

    # Safety crop
    if face_crop_bgr is None:
        x1, y1, x2, y2 = map(int, bbox_x1y1x2y2)
        h, w = full_image_bgr.shape[:2]
        face_crop_bgr = full_image_bgr[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]

    screen_score = detect_screen_artifacts(face_crop_bgr)
    results["screen"] = round(screen_score, 4)

    # SilentFace: convert to a 0-1 liveness score regardless of label
    # live + high conf → high score, spoof + high conf → low score
    sf_score = conf if is_live else (1.0 - conf)
    results["silentface"] = round(sf_score, 4)

    # screen_check is the most reliable signal for webcam/mobile spoofing
    # SilentFace is a soft hint only
    final_score = screen_score * 0.70 + sf_score * 0.30
    results["final"] = round(final_score, 4)

    print(f"[PIPELINE] screen={screen_score:.3f} sf={sf_score:.3f} "
          f"(raw_conf={conf:.3f}, live={is_live}) "
          f"→ final={final_score:.3f} threshold={FINAL_SCORE_THRESHOLD}")

    if final_score >= FINAL_SCORE_THRESHOLD:
        return True, results

    results["reason"] = (
        f"Failed: screen={screen_score:.3f} sf={sf_score:.3f} final={final_score:.3f}"
    )
    print(f"[PIPELINE] ❌ REJECT — {results['reason']}")
    return False, results
