from pathlib import Path
import uuid

from fastapi import HTTPException, UploadFile

from .config import ALLOWED_CONTENT_TYPES, MAX_FILE_SIZE, UPLOADS_DIR


def _safe_ext(filename: str, content_type: str) -> str:
    suffix = Path(filename).suffix.lower()
    allowed_suffixes = {".png", ".jpg", ".jpeg", ".webp", ".mp4"}
    if suffix in allowed_suffixes:
        return suffix
    mapping = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "video/mp4": ".mp4",
    }
    return mapping.get(content_type, "")


async def save_upload(file: UploadFile) -> tuple[str, int]:
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="unsupported file type")

    stored_name = f"{uuid.uuid4().hex}{_safe_ext(file.filename or '', file.content_type)}"
    target_path = UPLOADS_DIR / stored_name
    total_size = 0

    with target_path.open("wb") as out_file:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_FILE_SIZE:
                out_file.close()
                target_path.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail="file exceeds max size 25MB")
            out_file.write(chunk)

    if total_size == 0:
        target_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="empty file")

    return stored_name, total_size


def resolve_attachment_path(stored_name: str) -> Path:
    target = (UPLOADS_DIR / stored_name).resolve()
    uploads_root = UPLOADS_DIR.resolve()
    if uploads_root not in target.parents and target != uploads_root:
        raise HTTPException(status_code=400, detail="invalid attachment path")
    return target
