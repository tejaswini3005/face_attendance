import os
import sys
import torch
import cv2
import numpy as np
import builtins
from huggingface_hub import snapshot_download
from transformers import AutoModel
import transformers.dynamic_module_utils
from ..config import settings
from ..utils.alignment import REFERENCE_POINTS

# =========================================================
# FORCE FULL CODEBASE DOWNLOAD & PATH RESOLUTION
# =========================================================
print("[DEBUG] Fetching full CVLFace repository structure from Hugging Face...")
repo_dir = snapshot_download(
    repo_id="minchul/cvlface_adaface_vit_base_kprpe_webface4m"
)
if repo_dir not in sys.path:
    sys.path.insert(0, repo_dir)
    print(f"[DEBUG] Injected repository path: {repo_dir}")

# =========================================================
# PATCH 1: OVERRIDE BUILTIN OPEN FOR RELATIVE PATHS
# =========================================================
_original_open = builtins.open
def _patched_open(file, *args, **kwargs):
    if isinstance(file, str) and (file.startswith("pretrained_model/") or file.endswith(".yaml")):
        resolved_path = os.path.join(repo_dir, file)
        if os.path.exists(resolved_path):
            return _original_open(resolved_path, *args, **kwargs)
    return _original_open(file, *args, **kwargs)
builtins.open = _patched_open

# =========================================================
# PATCH 2: BYPASS HF "MODELS" PACKAGE VALIDATION
# =========================================================
_original_check_imports = transformers.dynamic_module_utils.check_imports
def _patched_check_imports(filename):
    try:
        return _original_check_imports(filename)
    except ImportError as e:
        if "requires the following packages that were not found in your environment: models" in str(e):
            return []  # pretend the 'models' package is available
        raise e
transformers.dynamic_module_utils.check_imports = _patched_check_imports

# =========================================================
# PATCH 3: RUNTIME HOOK FOR MULTIPROCESS WORKERS
# =========================================================
_original_get_class_in_module = transformers.dynamic_module_utils.get_class_in_module
def _patched_get_class_in_module(class_name, module_path, *args, **kwargs):
    if repo_dir not in sys.path:
        sys.path.insert(0, repo_dir)
    builtins.open = _patched_open
    return _original_get_class_in_module(class_name, module_path, *args, **kwargs)
transformers.dynamic_module_utils.get_class_in_module = _patched_get_class_in_module

class CVLFaceRecognizer:
    def __init__(self):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        print(f"[DEBUG] Loading CVLFace model to {self.device}...")
        self.model = AutoModel.from_pretrained(
            "minchul/cvlface_adaface_vit_base_kprpe_webface4m",
            trust_remote_code=True
        )
        self.model.to(self.device)
        self.model.eval()
        self.debug = settings.DEBUG

    def _align_face(self, face_crop_bgr, keypoints_5_rel):
        src_pts = keypoints_5_rel.astype(np.float32)
        dst_pts = REFERENCE_POINTS
        tform = cv2.estimateAffinePartial2D(src_pts, dst_pts, method=cv2.LMEDS)[0]
        if tform is None:
            aligned = cv2.resize(face_crop_bgr, (112, 112))
            scale = 112 / max(face_crop_bgr.shape[:2])
            kp_transformed = src_pts * scale
            return aligned, kp_transformed
        aligned = cv2.warpAffine(face_crop_bgr, tform, (112, 112))
        ones = np.column_stack((src_pts, np.ones(src_pts.shape[0])))
        kp_transformed = (tform @ ones.T).T
        return aligned, kp_transformed

    def get_embedding(self, face_crop_bgr, keypoints_5_rel, debug_id=None):
        aligned_face, aligned_kps = self._align_face(face_crop_bgr, keypoints_5_rel)
        if self.debug and debug_id:
            os.makedirs(settings.DEBUG_IMAGE_DIR, exist_ok=True)
            save_path = os.path.join(settings.DEBUG_IMAGE_DIR, f"aligned_{debug_id}.jpg")
            cv2.imwrite(save_path, aligned_face)
        kps_norm = ((aligned_kps / 112.0) * 2.0) - 1.0
        kps_tensor = torch.from_numpy(kps_norm).float().unsqueeze(0).to(self.device)
        rgb = cv2.cvtColor(aligned_face, cv2.COLOR_BGR2RGB)
        img_tensor = (rgb.astype(np.float32) / 127.5) - 1.0
        img_tensor = np.transpose(img_tensor, (2, 0, 1))
        img_tensor = torch.from_numpy(img_tensor).float().unsqueeze(0).to(self.device)
        with torch.no_grad():
            embedding = self.model(img_tensor, kps_tensor)
            if isinstance(embedding, torch.Tensor):
                embedding = embedding.cpu().numpy()
            embedding = embedding.flatten()
        embedding = embedding / (np.linalg.norm(embedding) + 1e-8)
        return embedding