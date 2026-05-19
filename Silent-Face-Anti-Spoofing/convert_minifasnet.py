import torch
import sys

sys.path.insert(0, '.')

from src.model_lib.MiniFASNet import MiniFASNetV2

# Create model
model = MiniFASNetV2(conv6_kernel=(5, 5))

# Load checkpoint
state_dict = torch.load(
    "Anti_Spoof_models/2.7_80x80_MiniFASNetV2.pth",
    map_location='cpu'
)

new_state_dict = {}
for k, v in state_dict.items():
    new_key = k.replace("module.", "")
    new_state_dict[new_key] = v

# Load weights
model.load_state_dict(new_state_dict)

model.eval()

# Dummy input
dummy = torch.randn(1, 3, 80, 80)

# Export ONNX
torch.onnx.export(
    model,
    dummy,
    "minifasnet.onnx",
    input_names=["input"],
    output_names=["output"],
    dynamic_axes={"input": {0: "batch"}},
    opset_version=12
)

print("MiniFASNet ONNX model saved.")
