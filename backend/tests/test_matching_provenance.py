import builtins
from contextlib import nullcontext

import numpy as np
import pytest
from PIL import Image

from app.ai.image_extractor import MobileNetFeatureExtractor, get_image_extractor
from app.services.matching_service import normalize_compatible_embedding


def test_mobilenet_embedding_has_pinned_provenance_and_is_normalized(tmp_path):
    class FakeTensor:
        def unsqueeze(self, _dimension):
            return self

    class FakeArray:
        def squeeze(self, _dimension):
            return self

        def cpu(self):
            return self

        def numpy(self):
            return np.array([3.0, 4.0] + [0.0] * 574, dtype="float32")

    extractor = object.__new__(MobileNetFeatureExtractor)
    extractor.model = "MobileNetV3-Small"
    extractor.embedding_model_id = MobileNetFeatureExtractor.EMBEDDING_MODEL_ID
    extractor.torch = type("Torch", (), {"no_grad": staticmethod(nullcontext),
                                         "flatten": staticmethod(lambda value, start: FakeArray())})
    extractor.transform = lambda image: FakeTensor()
    extractor.features = lambda value: value
    extractor.avgpool = lambda value: value
    image_path = tmp_path / "sample.png"
    Image.new("RGB", (8, 8), "red").save(image_path)
    from app.config import settings
    original = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = tmp_path
    try:
        vector = extractor.extract_from_path("sample.png")
    finally:
        settings.UPLOAD_DIR = original
    assert extractor.embedding_model_id == MobileNetFeatureExtractor.EMBEDDING_MODEL_ID
    assert vector.shape == (576,)
    assert np.linalg.norm(vector) == pytest.approx(1.0)


def test_model_loading_failure_disables_image_extraction_without_fallback(monkeypatch):
    MobileNetFeatureExtractor._instance = None
    original_import = builtins.__import__

    def fail_torch(name, *args, **kwargs):
        if name == "torch":
            raise ImportError("test model-loading failure")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_torch)
    extractor = get_image_extractor()
    assert extractor.embedding_model_id is None
    assert extractor.model is None
    with pytest.raises(RuntimeError, match="image embeddings are unavailable"):
        extractor.extract_from_path("unused.png")
    MobileNetFeatureExtractor._instance = None


def test_embedding_provenance_and_invalid_vectors_are_enforced():
    model_a = MobileNetFeatureExtractor.EMBEDDING_MODEL_ID
    vector = np.ones(576, dtype="float32")
    assert normalize_compatible_embedding(vector, model_a, None, 576) is None  # legacy unknown
    assert normalize_compatible_embedding(vector, model_a, "other-extractor:v1", 576) is None
    assert normalize_compatible_embedding(vector, model_a, model_a + ":different", 576) is None
    assert normalize_compatible_embedding(None, model_a, model_a, 576) is None
    assert normalize_compatible_embedding(np.full(576, np.nan), model_a, model_a, 576) is None
    assert normalize_compatible_embedding(np.zeros(576), model_a, model_a, 576) is None
    assert normalize_compatible_embedding(np.ones(575), model_a, model_a, 576) is None
    valid = normalize_compatible_embedding(vector, model_a, model_a, 576)
    assert np.linalg.norm(valid) == pytest.approx(1.0)
