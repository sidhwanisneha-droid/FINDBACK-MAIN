from PIL import Image
import numpy as np
from pathlib import Path
from typing import Union
from app.config import settings

class MobileNetFeatureExtractor:
    """
    Lightweight CPU-optimized image feature extractor using MobileNetV3-Small.
    - Model size: ~10 MB
    - Zero GPU requirements
    - Inference latency: ~15 ms on CPU
    - Feature dimension: 576 floats, L2-normalized for Cosine Similarity.
    """
    _instance = None
    # Pin the exact torchvision weights and preprocessing used to produce vectors.
    EMBEDDING_MODEL_ID = (
        "torchvision:mobilenet_v3_small:IMAGENET1K_V1:pil-rgb:"
        "resize224x224-bilinear-antialias:imagenet-mean-std:v1"
    )

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(MobileNetFeatureExtractor, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if getattr(self, "_initialized", False):
            return

        self.model = None
        self.embedding_model_id = None
        try:
            import torch
            import torch.nn as nn
            from torchvision import models, transforms
            weights = models.MobileNet_V3_Small_Weights.IMAGENET1K_V1
            full_model = models.mobilenet_v3_small(weights=weights).eval()
            self.features = full_model.features
            self.avgpool = nn.AdaptiveAvgPool2d(1)
            self.transform = transforms.Compose([
                transforms.Resize((224, 224)), transforms.ToTensor(),
                transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
            ])
            self.torch = torch
            self.model = "MobileNetV3-Small"
            self.embedding_model_id = self.EMBEDDING_MODEL_ID
        except Exception as exc:
            # Different feature spaces must never be silently mixed. Text matching
            # remains available when model loading is unavailable.
            self.model = None
            self.load_error = str(exc)
            print(f"[AI Engine] MobileNet unavailable; image matching disabled: {exc}")
        self._initialized = True
        if self.embedding_model_id:
            print("[AI Engine] MobileNetV3-Small ready (Dimension: 576, Device: CPU).")

    def extract_from_path(self, image_rel_path: str) -> np.ndarray:
        """
        Extracts an L2-normalized 576-D embedding from an uploaded image relative path.
        """
        if self.model is None or self.embedding_model_id is None:
            raise RuntimeError("Compatible MobileNet image embeddings are unavailable")
        # Resolve path
        clean_path = image_rel_path.lstrip("/").replace("uploads/", "")
        abs_path = settings.UPLOAD_DIR / clean_path

        if not abs_path.exists():
            raise FileNotFoundError(f"Image not found at {abs_path}")

        image = Image.open(abs_path).convert("RGB")
        tensor = self.transform(image).unsqueeze(0)
        with self.torch.no_grad():
            feat = self.features(tensor)
            pooled = self.avgpool(feat)
            embedding = self.torch.flatten(pooled, 1).squeeze(0).cpu().numpy().astype("float32")
        norm = float(np.linalg.norm(embedding))
        if embedding.size != 576 or not np.isfinite(embedding).all() or norm <= 1e-12:
            raise ValueError("MobileNet produced an invalid image embedding")
        embedding /= norm

        return embedding

# Singleton accessor
def get_image_extractor() -> MobileNetFeatureExtractor:
    return MobileNetFeatureExtractor()
