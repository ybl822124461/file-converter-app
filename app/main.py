from __future__ import annotations

import json
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from PIL import UnidentifiedImageError

from app.converters.image import normalize_format
from app.converters.pdf import IMAGE_BUNDLE_FORMAT
from app.converters.registry import (
    IMAGE_SOURCE_FORMATS,
    allowed_targets,
    convert_file,
    detect_format,
    is_supported_conversion,
    supported_extensions,
)
from app.db import (
    ConversionTaskRecord,
    StoredFileRecord,
    create_conversion_task,
    create_stored_file,
    default_expires_at,
    delete_file_record,
    get_conversion_task,
    get_stored_file,
    init_db,
    isoformat,
    list_expired_files,
    list_tasks_for_file,
    update_conversion_task,
    utc_now,
)
from app.paths import BASE_DIR, default_storage_dir
from app.previews import generate_preview, preview_path


STATIC_DIR = BASE_DIR / "app" / "static"
STORAGE_DIR = default_storage_dir()
UPLOAD_DIR = STORAGE_DIR / "uploads"
OUTPUT_DIR = STORAGE_DIR / "outputs"
PREVIEW_DIR = STORAGE_DIR / "previews"
MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_BATCH_FILES = 20


for directory in (UPLOAD_DIR, OUTPUT_DIR, PREVIEW_DIR):
    directory.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    cleanup_expired_files()
    yield


init_db()

app = FastAPI(title="File Converter App", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConversionRequest(BaseModel):
    file_id: str
    target_format: str


def upload_payload(stored: StoredFileRecord) -> dict:
    return {
        **asdict(stored),
        "targets": allowed_targets(stored.source_format),
        "max_size_mb": MAX_FILE_SIZE // 1024 // 1024,
        "preview_url": f"/api/files/{stored.id}/preview",
    }


def task_payload(task: ConversionTaskRecord) -> dict:
    payload = asdict(task)
    source = get_stored_file(task.file_id)
    if source:
        payload["source"] = asdict(source)
    return payload


def save_uploaded_file(
    upload: UploadFile,
    allowed_extensions: set[str],
    unsupported_detail: str = "当前仅支持 jpg、png、webp、pdf 文件",
) -> tuple[Path, str]:
    suffix = normalize_format(Path(upload.filename or "").suffix)
    if suffix not in allowed_extensions:
        raise HTTPException(status_code=400, detail=unsupported_detail)

    file_id = uuid4().hex
    saved_path = UPLOAD_DIR / f"{file_id}.{suffix}"

    total = 0
    with saved_path.open("wb") as target:
        while chunk := upload.file.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_FILE_SIZE:
                saved_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="文件不能超过 25MB")
            target.write(chunk)

    return saved_path, suffix


def save_upload(upload: UploadFile) -> StoredFileRecord:
    saved_path, suffix = save_uploaded_file(upload, supported_extensions())

    try:
        detected = detect_format(saved_path, suffix)
    except UnidentifiedImageError as exc:
        saved_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="无法识别图片文件") from exc
    except ValueError as exc:
        saved_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="无法识别或不支持该文件") from exc

    now = utc_now()
    stored = StoredFileRecord(
        id=saved_path.stem,
        original_name=upload.filename or saved_path.name,
        source_format=normalize_format(detected),
        path=str(saved_path),
        created_at=isoformat(now),
        expires_at=default_expires_at(now),
    )
    create_stored_file(stored)
    return stored


def save_upload_batch(uploads: list[UploadFile]) -> StoredFileRecord:
    if len(uploads) < 2:
        raise HTTPException(status_code=400, detail="请至少选择 2 个图片文件")
    if len(uploads) > MAX_BATCH_FILES:
        raise HTTPException(status_code=400, detail=f"一次最多支持 {MAX_BATCH_FILES} 个图片文件")

    saved_paths: list[Path] = []
    manifest_files: list[dict] = []
    image_extensions = IMAGE_SOURCE_FORMATS | {"jpeg"}

    try:
        for upload in uploads:
            saved_path, suffix = save_uploaded_file(
                upload,
                image_extensions,
                unsupported_detail="批量合并仅支持 jpg、png、webp 图片文件",
            )
            saved_paths.append(saved_path)
            detected = detect_format(saved_path, suffix)
            if detected not in IMAGE_SOURCE_FORMATS:
                raise HTTPException(status_code=400, detail="批量合并仅支持图片文件")
            manifest_files.append(
                {
                    "original_name": upload.filename or saved_path.name,
                    "source_format": detected,
                    "path": str(saved_path),
                }
            )
    except UnidentifiedImageError as exc:
        for path in saved_paths:
            path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="无法识别图片文件") from exc
    except ValueError as exc:
        for path in saved_paths:
            path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="批量合并仅支持 jpg、png、webp 图片文件") from exc
    except Exception:
        for path in saved_paths:
            path.unlink(missing_ok=True)
        raise

    file_id = uuid4().hex
    manifest_path = UPLOAD_DIR / f"{file_id}.json"
    manifest_path.write_text(json.dumps({"files": manifest_files}, ensure_ascii=False), encoding="utf-8")

    now = utc_now()
    stored = StoredFileRecord(
        id=file_id,
        original_name="merged_images",
        source_format=IMAGE_BUNDLE_FORMAT,
        path=str(manifest_path),
        created_at=isoformat(now),
        expires_at=default_expires_at(now),
    )
    create_stored_file(stored)
    return stored


def run_conversion(task_id: str) -> None:
    task = get_conversion_task(task_id)
    if not task:
        return

    source = get_stored_file(task.file_id)
    if not source or not Path(source.path).exists():
        update_conversion_task(
            task_id,
            status="failed",
            error="源文件不存在或已过期",
        )
        return

    update_conversion_task(task_id, status="processing", error=None)
    try:
        result = convert_file(
            source_path=Path(source.path),
            source_format=source.source_format,
            original_name=source.original_name,
            target_format=task.target_format,
            task_id=task.id,
            output_dir=OUTPUT_DIR,
        )
    except Exception:
        update_conversion_task(
            task_id,
            status="failed",
            error="转换失败，请检查文件是否损坏或格式是否受支持",
        )
        return

    update_conversion_task(
        task_id,
        status="success",
        output_name=result.output_name,
        output_path=str(result.output_path),
        error=None,
    )


def delete_stored_file_assets(stored: StoredFileRecord) -> dict:
    removed_uploads = 0
    removed_outputs = 0
    removed_previews = 0

    upload_path = Path(stored.path)
    if stored.source_format == IMAGE_BUNDLE_FORMAT and upload_path.exists():
        payload = json.loads(upload_path.read_text(encoding="utf-8"))
        for item in payload.get("files", []):
            bundled_path = Path(item["path"])
            if bundled_path.exists():
                bundled_path.unlink()
                removed_uploads += 1

    if upload_path.exists():
        upload_path.unlink()
        removed_uploads += 1

    preview_file = preview_path(stored.id, PREVIEW_DIR)
    if preview_file.exists():
        preview_file.unlink()
        removed_previews += 1

    for task in list_tasks_for_file(stored.id):
        if task.output_path and Path(task.output_path).exists():
            Path(task.output_path).unlink()
            removed_outputs += 1

    delete_file_record(stored.id)

    return {
        "removed_uploads": removed_uploads,
        "removed_outputs": removed_outputs,
        "removed_previews": removed_previews,
    }


def cleanup_expired_files() -> dict:
    expired_files = list_expired_files()
    removed_uploads = 0
    removed_outputs = 0
    removed_previews = 0

    for stored in expired_files:
        result = delete_stored_file_assets(stored)
        removed_uploads += result["removed_uploads"]
        removed_outputs += result["removed_outputs"]
        removed_previews += result["removed_previews"]

    return {
        "expired_files": len(expired_files),
        "removed_uploads": removed_uploads,
        "removed_outputs": removed_outputs,
        "removed_previews": removed_previews,
    }


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/files/upload")
def upload_file(file: UploadFile = File(...)) -> dict:
    stored = save_upload(file)
    return upload_payload(stored)


@app.post("/api/files/upload-batch")
def upload_file_batch(files: list[UploadFile] = File(...)) -> dict:
    stored = save_upload_batch(files)
    return upload_payload(stored)


@app.get("/api/files/{file_id}/preview")
def preview_file(file_id: str) -> FileResponse:
    stored = get_stored_file(file_id)
    if not stored:
        raise HTTPException(status_code=404, detail="文件不存在或已过期")

    existing_preview = preview_path(stored.id, PREVIEW_DIR)
    if existing_preview.exists():
        return FileResponse(existing_preview, media_type="image/png")

    try:
        generated = generate_preview(
            file_id=stored.id,
            source_format=stored.source_format,
            source_path=Path(stored.path),
            preview_dir=PREVIEW_DIR,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="文件不存在或已过期") from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail="无法生成文件预览") from exc

    return FileResponse(generated, media_type="image/png")


@app.delete("/api/files/{file_id}")
def delete_file(file_id: str) -> dict:
    stored = get_stored_file(file_id)
    if not stored:
        raise HTTPException(status_code=404, detail="文件不存在或已过期")

    result = delete_stored_file_assets(stored)
    return {"deleted": True, "file_id": file_id, **result}


@app.post("/api/conversions")
def create_conversion(payload: ConversionRequest, background_tasks: BackgroundTasks) -> dict:
    source = get_stored_file(payload.file_id)
    if not source or not Path(source.path).exists():
        raise HTTPException(status_code=404, detail="文件不存在或已过期")

    target_format = normalize_format(payload.target_format)
    if target_format == source.source_format:
        raise HTTPException(status_code=400, detail="目标格式不能与源格式相同")
    if not is_supported_conversion(source.source_format, target_format):
        raise HTTPException(status_code=400, detail="不支持该转换")

    now = isoformat(utc_now())
    task = ConversionTaskRecord(
        id=uuid4().hex,
        file_id=source.id,
        target_format=target_format,
        status="pending",
        output_name=None,
        output_path=None,
        error=None,
        created_at=now,
        updated_at=now,
    )
    create_conversion_task(task)
    background_tasks.add_task(run_conversion, task.id)

    return task_payload(task)


@app.get("/api/conversions/{task_id}")
def get_conversion(task_id: str) -> dict:
    task = get_conversion_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task_payload(task)


@app.get("/api/conversions/{task_id}/download")
def download_conversion(task_id: str) -> FileResponse:
    task = get_conversion_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status != "success" or not task.output_path:
        raise HTTPException(status_code=409, detail="任务尚未成功完成")

    output_path = Path(task.output_path)
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="结果文件不存在或已清理")

    return FileResponse(
        output_path,
        filename=task.output_name or output_path.name,
        media_type="application/octet-stream",
    )


@app.post("/api/maintenance/cleanup")
def cleanup_expired() -> dict:
    return cleanup_expired_files()


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
