"""
Converts MiniFASNet .pth models to ONNX format.
Run once: python backend/convert_fasnet_onnx.py
"""
import sys
import os
import torch
import numpy as np
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
SILENT_FACE_ROOT = BACKEND_ROOT / "models" / "Silent-Face-Anti-Spoofing"
MODEL_DIR = SILENT_FACE_ROOT / "resources" / "anti_spoof_models"
ONNX_DIR = BACKEND_ROOT / "models" / "fasnet_onnx"
ONNX_DIR.mkdir(exist_ok=True)

sys.path.insert(0, str(SILENT_FACE_ROOT))

from src.utility import parse_model_name
from src.model_lib.MiniFASNet import MiniFASNetV2, MiniFASNetV1SE

MODEL_MAP = {
    "MiniFASNetV2":   lambda: MiniFASNetV2(num_classes=3, conv6_kernel=(5, 5)),
    "MiniFASNetV1SE": lambda: MiniFASNetV1SE(num_classes=3, conv6_kernel=(5, 5)),
}


def convert(pth_path: Path):
    model_name = pth_path.name
    h_input, w_input, model_type, scale = parse_model_name(model_name)
    print(f"Converting {model_name} → type={model_type} input=({h_input}x{w_input})")

    factory = MODEL_MAP.get(model_type)
    if factory is None:
        print(f"  Unknown model type {model_type}, skipping")
        return

    model = factory()
    state = torch.load(str(pth_path), map_location="cpu", weights_only=False)
    # strip 'module.' prefix if saved with DataParallel
    # Remap V1SE SE module key names (se_fc1 → se_module.fc1 etc)
    remapped = {}
    for k, v in state.items():
        k = k.replace("module.", "")
        k = k.replace("se_fc1", "se_module.fc1")
        k = k.replace("se_fc2", "se_module.fc2")
        k = k.replace("se_bn1", "se_module.bn1")
        k = k.replace("se_bn2", "se_module.bn2")
        remapped[k] = v
    state = remapped
    model.load_state_dict(state, strict=False)
    model.eval()

    dummy = torch.zeros(1, 3, h_input, w_input)
    onnx_name = pth_path.stem + ".onnx"
    onnx_path = ONNX_DIR / onnx_name

    torch.onnx.export(
        model,
        dummy,
        str(onnx_path),
        input_names=["input"],
        output_names=["output"],
        opset_version=11,
        dynamic_axes={"input": {0: "batch"}, "output": {0: "batch"}},
    )
    print(f"  Saved → {onnx_path}")


if __name__ == "__main__":
    pth_files = list(MODEL_DIR.glob("*.pth"))
    if not pth_files:
        print(f"No .pth files found in {MODEL_DIR}")
        sys.exit(1)

    for pth in pth_files:
        convert(pth)

    print("\nDone. ONNX models saved to:", ONNX_DIR)
