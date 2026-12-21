import io

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings, settings
from app.utils.image_utils import MAX_FILE_SIZE, save_and_resize_image


def test_production_requires_independent_secrets_and_cors(monkeypatch):
    monkeypatch.setenv("FINDBACK_ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "j" * 40)
    monkeypatch.setenv("VERIFICATION_SECRET", "v" * 40)
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    with pytest.raises(RuntimeError, match="CORS_ALLOWED_ORIGINS"):
        Settings()


def test_production_rejects_shared_secrets_and_wildcard_cors(monkeypatch):
    monkeypatch.setenv("FINDBACK_ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.setenv("VERIFICATION_SECRET", "x" * 40)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://demo.example")
    with pytest.raises(RuntimeError, match="distinct"):
        Settings()
    monkeypatch.setenv("VERIFICATION_SECRET", "y" * 40)
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*")
    with pytest.raises(RuntimeError, match="Wildcard"):
        Settings()


def test_database_url_missing_is_clear(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL is required"):
        _ = Settings().DATABASE_URL


def test_upload_validates_and_stores_image(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    buffer = io.BytesIO()
    Image.new("RGB", (40, 25), "navy").save(buffer, "JPEG")
    upload = UploadFile(filename="item.jpg", file=io.BytesIO(buffer.getvalue()))
    path = save_and_resize_image(upload)
    stored = tmp_path / path.rsplit("/", 1)[1]
    assert path.startswith("/uploads/") and stored.is_file()
    with Image.open(stored) as saved:
        assert saved.format == "JPEG"
        assert saved.size == (40, 25)


def test_upload_rejects_corrupt_content_and_extension_mismatch(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    with pytest.raises(HTTPException) as corrupt:
        save_and_resize_image(UploadFile(filename="x.jpg", file=io.BytesIO(b"not an image")))
    assert corrupt.value.status_code == 400
    png = io.BytesIO()
    Image.new("RGB", (2, 2)).save(png, "PNG")
    with pytest.raises(HTTPException) as mismatch:
        save_and_resize_image(UploadFile(filename="x.jpg", file=io.BytesIO(png.getvalue())))
    assert mismatch.value.status_code == 400


def test_upload_enforces_maximum_size(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    with pytest.raises(HTTPException) as too_large:
        save_and_resize_image(UploadFile(filename="x.jpg", file=io.BytesIO(b"x" * (MAX_FILE_SIZE + 1))))
    assert too_large.value.status_code == 413


def test_cors_preflight_allows_only_configured_origin(monkeypatch):
    from app import main
    monkeypatch.setattr(main, "init_db", lambda: None)
    with TestClient(main.app) as client:
        allowed = client.options("/api/health", headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        })
        denied = client.options("/api/health", headers={
            "Origin": "https://unlisted.invalid",
            "Access-Control-Request-Method": "GET",
        })
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in denied.headers


def test_database_initialization_failure_aborts_startup(monkeypatch):
    from app import main
    def fail():
        raise OSError("private db detail")
    monkeypatch.setattr(main, "init_db", fail)
    with pytest.raises(RuntimeError, match="startup aborted"):
        with TestClient(main.app):
            pass
