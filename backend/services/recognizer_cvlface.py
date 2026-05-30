import os
import sys
import torch
import cv2
import numpy as np
from transformers import AutoModel
from ..config import settings
from ..utils.alignment import REFERENCE_POINTS

class CVLFaceRecognizer:
    def __init__(self):
        # Route directly to your offline local assets folder
        backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        local_model_path = os.path.join(backend_dir, "models", "cvlface")
        
        print(f"[DEBUG] Loading local CVLFace model offline from: {local_model_path}")
        
        # Inject local path into sys paths for internal execution references
        if local_model_path not in sys.path:
            sys.path.insert(0, local_model_path)

        # Force strict CPU execution context
        self.device = torch.device("cpu")
        
        # Load local configuration completely isolated from the web
        original_dir = os.getcwd()
        os.chdir(local_model_path)
        self.model = AutoModel.from_pretrained(
            local_model_path,
            local_files_only=True,
            trust_remote_code=True
        )
        os.chdir(original_dir)
        self.model.to(self.device)
        self.model.eval()

    def _align_face(self, face_crop_bgr, keypoints_5_rel):
        """
        Align face using 5-point landmarks if valid, otherwise use simple resize.
        Robust fallback for poor/missing keypoints.
        """
        src_pts = keypoints_5_rel.astype(np.float32)
        dst_pts = REFERENCE_POINTS
        
        # Check if keypoints are valid (not NaN, within bounds, reasonable spread)
        valid = (
            not np.isnan(src_pts).any() and
            np.all(src_pts >= 0) and
            np.all(src_pts[:, 0] < face_crop_bgr.shape[1]) and
            np.all(src_pts[:, 1] < face_crop_bgr.shape[0]) and
            (src_pts.max(axis=0) - src_pts.min(axis=0)).min() > 5  # min 5px spread
        )
        
        print(f"[ALIGN] valid={valid}, src_pts={src_pts}")
        if not valid:
            # Keypoints are unreliable, use simple resize
            aligned = cv2.resize(face_crop_bgr, (112, 112))
            h, w = face_crop_bgr.shape[:2]
            scale = np.array([112.0 / w, 112.0 / h], dtype=np.float32)
            return aligned, src_pts * scale
        
        # Try affine alignment with RANSAC-like robustness
        try:
            tform = cv2.estimateAffinePartial2D(src_pts, dst_pts, method=cv2.LMEDS)[0]
            if tform is None:
                aligned = cv2.resize(face_crop_bgr, (112, 112))
                h, w = face_crop_bgr.shape[:2]
                scale = np.array([112.0 / w, 112.0 / h], dtype=np.float32)
                return aligned, src_pts * scale
            
            aligned = cv2.warpAffine(face_crop_bgr, tform, (112, 112))
            ones = np.column_stack((src_pts, np.ones(src_pts.shape[0])))
            kp_transformed = (tform @ ones.T).T
            return aligned, kp_transformed
        except Exception as e:
            # Alignment failed, fallback to resize
            aligned = cv2.resize(face_crop_bgr, (112, 112))
            h, w = face_crop_bgr.shape[:2]
            scale = np.array([112.0 / w, 112.0 / h], dtype=np.float32)
            return aligned, src_pts * scale

    @staticmethod
    def _brightness_variants(img_bgr: np.ndarray):
        """Generate 3 brightness variants for TTA. Returns list of BGR images."""
        variants = [img_bgr]
        gray_mean = np.mean(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY))
        # Only add dark/bright variants when they'd actually help
        if gray_mean < 140:  # image is darkish — add a brightened version
            bright = np.clip(img_bgr.astype(np.float32) * 1.4, 0, 255).astype(np.uint8)
            variants.append(bright)
        if gray_mean > 80:   # image is brightish — add a darkened version
            dark = np.clip(img_bgr.astype(np.float32) * 0.7, 0, 255).astype(np.uint8)
            variants.append(dark)
        return variants

    def _img_to_tensor(self, img_bgr: np.ndarray):
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        t = (rgb.astype(np.float32) / 127.5) - 1.0
        return torch.from_numpy(np.transpose(t, (2, 0, 1))).float().unsqueeze(0).to(self.device)

    def get_embedding(self, face_crop_bgr, keypoints_5_rel, debug_id=None):
        aligned_face, aligned_kps = self._align_face(face_crop_bgr, keypoints_5_rel)

        kps_norm = ((aligned_kps / 112.0) * 2.0) - 1.0
        kps_tensor = torch.from_numpy(kps_norm).float().unsqueeze(0).to(self.device)

        variants = self._brightness_variants(aligned_face)
        embeddings = []
        with torch.no_grad():
            for v in variants:
                out = self.model(self._img_to_tensor(v), kps_tensor)
                if isinstance(out, torch.Tensor):
                    out = out.cpu().numpy()
                out = out.flatten()
                out = out / (np.linalg.norm(out) + 1e-8)
                embeddings.append(out)

        # Average TTA embeddings then re-normalise
        final = np.mean(embeddings, axis=0)
        return final / (np.linalg.norm(final) + 1e-8)