"""
Independent PaddleOCR Validation Script (No Django dependencies required).
Tests PaddleOCR inference on CPU with PP-OCRv6 without oneDNN/PIR crashes.
Usage:
    python test_ocr.py [optional_path_to_image]
"""
import os
import sys
from pathlib import Path

# Configure workspace cache paths to prevent permission issues
BASE_DIR = Path(__file__).resolve().parent
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(BASE_DIR / ".paddlex"))
os.environ.setdefault("PADDLE_HOME", str(BASE_DIR / ".paddleocr"))

# Configure stable PaddlePaddle CPU inference flags
os.environ["FLAGS_enable_pir_api"] = "0"
os.environ["FLAGS_use_mkldnn"] = "0"
os.environ["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = "False"
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"

import cv2
import numpy as np

def run_test(image_path=None):
    print("==================================================")
    print("Initializing standalone PaddleOCR engine on CPU...")
    print("==================================================")
    
    from paddleocr import PaddleOCR
    
    ocr = PaddleOCR(
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        lang="en",
    )
    
    if image_path and os.path.exists(image_path):
        print(f"Testing on provided image: {image_path}")
        img = cv2.imread(image_path)
    else:
        # Check if local test_page.png exists
        default_img = os.path.join(os.path.dirname(__file__), "test_page.png")
        if os.path.exists(default_img):
            print(f"Testing on default sample page: {default_img}")
            img = cv2.imread(default_img)
        else:
            print("Generating synthetic test image...")
            img = np.zeros((120, 600, 3), dtype=np.uint8)
            cv2.putText(img, "Qbank AI Paper Extraction System", (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    
    if img is None:
        print("ERROR: Failed to load image.")
        sys.exit(1)
        
    print("Running OCR inference...")
    results = ocr.predict(img)
    
    if not results or not results[0]:
        print("OCR returned no results.")
        return
        
    first = results[0]
    rec_texts = []
    rec_scores = []
    
    if hasattr(first, "get"):
        rec_texts = list(first.get("rec_texts", []))
        rec_scores = list(first.get("rec_scores", []))
    elif isinstance(first, list):
        for line in first:
            if isinstance(line, (list, tuple)) and len(line) == 2 and isinstance(line[1], (list, tuple)):
                rec_texts.append(line[1][0])
                rec_scores.append(line[1][1])
                
    print("==================================================")
    print(f"SUCCESS: Extracted {len(rec_texts)} text blocks.")
    if rec_scores:
        print(f"Average Confidence: {np.mean(rec_scores):.4f}")
    print("Sample Extracted Text:")
    for t in rec_texts[:10]:
        print(f"  - {t}")
    print("==================================================")

if __name__ == "__main__":
    img_arg = sys.argv[1] if len(sys.argv) > 1 else None
    run_test(img_arg)
