# File: texture_check.py
import cv2
import numpy as np
from skimage import feature

def check_texture_lbp(face_bgr):
    """
    Analyzes the MACRO-texture of a face. 
    Uses Gaussian Blur and a larger radius to ignore camera static/grain.
    """
    gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
    
    # 1. Melt away the digital camera grain using a strong Gaussian Blur
    gray_blurred = cv2.GaussianBlur(gray, (7, 7), 0)
    
    # 2. Increase Radius to look for structural skin details, skipping pixel noise
    radius = 5
    n_points = 8 * radius
    
    # Compute LBP on the blurred image
    lbp = feature.local_binary_pattern(gray_blurred, n_points, radius, method="uniform")
    
    # Calculate the histogram of the LBP
    n_bins = int(lbp.max() + 1)
    hist, _ = np.histogram(lbp.ravel(), density=True, bins=n_bins, range=(0, n_bins))
    
    # Calculate Shannon Entropy
    entropy = -np.sum(hist * np.log2(hist + 1e-7))
    
    print(f"[DEBUG TEXTURE] Macro Shannon Entropy: {entropy:.4f}")
    
    # NOTE: Because we blurred the image and increased the radius, 
    # the entropy scores will be MUCH LOWER than 4.0 now.
    
    # You will need to check your logs and adjust these numbers!
    # Example: If dummy scores 1.2 and real face scores 2.1...
    if entropy < 1.5: 
        return 0.0 # Definitely plastic/smooth
    elif entropy > 1.9:
        return 1.0 # Definitely real skin
    else:
        return (entropy - 1.5) / 0.4