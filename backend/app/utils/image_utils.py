import io
import uuid
from PIL import Image
from fastapi import HTTPException, UploadFile
from app.config import settings

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

def save_and_resize_image(upload_file: UploadFile) -> str:
    """
    Validates file format, compresses and resizes to max dimension 800px for storage,
    saving disk space and network bandwidth, while returning the relative web path.
    """
    filename = upload_file.filename or "upload.jpg"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported image type '.{ext}'. Allowed types: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    # Bound the read before decoding: UploadFile is spooled, but its size is not
    # otherwise constrained by this application.
    try:
        contents = upload_file.file.read(MAX_FILE_SIZE + 1)
        if len(contents) > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="Image exceeds the 10 MB upload limit.")
        upload_file.file.seek(0)
        with Image.open(io.BytesIO(contents)) as probe:
            image_format = (probe.format or "").upper()
            probe.verify()
        expected_formats = {"jpg": {"JPEG"}, "jpeg": {"JPEG"}, "png": {"PNG"}, "webp": {"WEBP"}}
        if image_format not in expected_formats[ext]:
            raise HTTPException(status_code=400, detail="Image contents do not match the filename extension.")
        image = Image.open(io.BytesIO(contents))
        image.load()
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        elif image.mode == "L":
            image = image.convert("RGB")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid or corrupt image file.")

    # Resize proportionally if larger than 800px
    max_dim = 800
    if max(image.size) > max_dim:
        image.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

    # Generate unique filename
    unique_name = f"{uuid.uuid4().hex}.jpg"
    dest_dir = settings.UPLOAD_DIR.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = (dest_dir / unique_name).resolve()
    if dest_path.parent != dest_dir:
        raise HTTPException(status_code=400, detail="Invalid upload destination.")

    # Save compressed JPEG with 85% quality
    try:
        image.save(dest_path, format="JPEG", quality=85, optimize=True)
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Image could not be stored.") from exc

    # Return relative URL path
    return f"/uploads/{unique_name}"
