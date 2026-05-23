import torch
from depth_anything_v2.dpt import DepthAnythingV2

model_configs = {
    'vits': {
        'encoder': 'vits',
        'features': 64,
        'out_channels': [48, 96, 192, 384]
    }
}

model = DepthAnythingV2(**model_configs['vits'])

model.load_state_dict(
    torch.load(
        'checkpoints/depth_anything_v2_vits.pth',
        map_location='cpu'
    )
)

model.eval()

dummy_input = torch.randn(1, 3, 518, 518)

torch.onnx.export(
    model,
    dummy_input,
    "depth_anything_v2_vits.onnx",
    input_names=["input"],
    output_names=["depth"],
    opset_version=17
)

print("Export complete")
