import cv2
import numpy as np
import insightface
from insightface.app import FaceAnalysis


class CVLFaceRecognizer:
    """
    Drop-in replacement for CVLFace using InsightFace buffalo_l.
    buffalo_l uses AdaFace-quality recognition trained on WebFace600K —
    explicitly robust to lighting changes, blur, and low-res webcam input.
    Same get_embedding() interface as before — nothing else needs to change.
    """

    def __init__(self):
        print("[DEBUG] Loading InsightFace buffalo_l recognizer...")
        self.app = FaceAnalysis(
            name="buffalo_l",
            providers=["CPUExecutionProvider"]
        )
        self.app.prepare(ctx_id=-1, det_size=(640, 640))
        # Grab only the recognition model for embedding extraction
        self.rec_model = self.app.models.get("recognition")
        if self.rec_model is None:
            self.rec_model = [m for m in self.app.models.values()
                              if hasattr(m, 'get_feat')][0]
        print("[DEBUG] InsightFace buffalo_l loaded successfully")

    def _align_face(self, face_crop_bgr, keypoints_5):
        """
        Affine-align face to 112x112 using 5-point landmarks.
        InsightFace uses the same ArcFace reference points.
        """
        from insightface.utils import face_align
        kps = np.array(keypoints_5, dtype=np.float32)
        if kps.ndim == 2 and kps.shape == (5, 2):
            try:
                aligned = face_align.norm_crop(face_crop_bgr, landmark=kps)
                return aligned
            except Exception:
                pass
        return cv2.resize(face_crop_bgr, (112, 112))

    @staticmethod
    def _lighting_variants(img_bgr: np.ndarray):
        """
        Generate appearance-robust variants for TTA.
        Covers lighting changes, skin texture (dirty/oily face), and hairstyle
        by cropping to the central facial region (eyes/nose/mouth) which is
        stable across haircut and hygiene changes.
        """
        variants = [img_bgr]
        f = img_bgr.astype(np.float32)
        gray_mean = np.mean(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY))
        h, w = img_bgr.shape[:2]

        # CLAHE — fixes uneven/patchy lighting and skin texture differences
        lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l_eq = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4)).apply(l)
        variants.append(cv2.cvtColor(cv2.merge([l_eq, a, b]), cv2.COLOR_LAB2BGR))

        # Central crop: removes forehead/hair from embedding — robust to hairstyle changes
        cy, cx = int(h * 0.18), int(w * 0.10)
        face_center = img_bgr[cy: h - int(h * 0.05), cx: w - cx]
        if face_center.size > 0:
            variants.append(cv2.resize(face_center, (w, h)))

        if gray_mean < 150:
            variants.append(np.clip(f * 1.6, 0, 255).astype(np.uint8))
        if gray_mean > 70:
            variants.append(np.clip(f * 0.6, 0, 255).astype(np.uint8))

        return variants

    def get_embedding(self, face_crop_bgr, keypoints_5_rel, debug_id=None):
        """
        Extract a 512-d normalised face embedding.
        keypoints_5_rel: 5x2 landmarks relative to face_crop_bgr origin.
        """
        aligned = self._align_face(face_crop_bgr, keypoints_5_rel)

        variants = self._lighting_variants(aligned)
        embeddings = []
        sharpness_weights = []

        for v in variants:
            # InsightFace expects BGR 112x112
            img = cv2.resize(v, (112, 112))
            feat = self.rec_model.get_feat(img)
            if feat is None:
                continue
            feat = feat.flatten()
            norm = np.linalg.norm(feat)
            if norm < 1e-6:
                continue
            embeddings.append(feat / norm)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            sharpness_weights.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))

        if not embeddings:
            # fallback: single pass no TTA
            img = cv2.resize(aligned, (112, 112))
            feat = self.rec_model.get_feat(img).flatten()
            return feat / (np.linalg.norm(feat) + 1e-8)

        weights = np.clip(sharpness_weights, 1.0, None)
        weights = weights / weights.sum()
        final = np.average(embeddings, axis=0, weights=weights)
        return final / (np.linalg.norm(final) + 1e-8)
