from ultralytics import YOLO

model = YOLO("yolov8n-face.pt")   # use face-trained model
model.export(format="onnx")
