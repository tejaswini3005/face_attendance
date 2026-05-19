import cv2
import numpy as np

REFERENCE_POINTS = np.array([
    [30.2946, 51.6963],   # left eye
    [65.5318, 51.6963],   # right eye
    [48.0252, 71.7366],   # nose
    [33.5493, 92.3655],   # left mouth
    [62.7299, 92.3655]    # right mouth
], dtype=np.float32)

def align_face(image, landmarks):
    """landmarks: (5,2) array of facial landmarks (eye,eye,nose,mouth,mouth)"""
    tform = cv2.estimateAffinePartial2D(landmarks, REFERENCE_POINTS, method=cv2.LMEDS)[0]
    aligned = cv2.warpAffine(image, tform, (112, 112))
    return aligned