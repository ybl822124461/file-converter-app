from __future__ import annotations

from datetime import timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import db
from app import main


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    upload_dir = tmp_path / "uploads"
    output_dir = tmp_path / "outputs"
    preview_dir = tmp_path / "previews"
    upload_dir.mkdir()
    output_dir.mkdir()
    preview_dir.mkdir()

    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "app.db")
    monkeypatch.setattr(main, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(main, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(main, "PREVIEW_DIR", preview_dir)

    db.init_db()
    db.reset_db()

    with TestClient(main.app) as test_client:
        yield test_client


def make_image(format_name: str = "PNG", mode: str = "RGB") -> bytes:
    image = Image.new(mode, (8, 8), (255, 0, 0, 128) if mode == "RGBA" else (255, 0, 0))
    buffer = BytesIO()
    image.save(buffer, format=format_name)
    return buffer.getvalue()


def make_pdf() -> bytes:
    image = Image.new("RGB", (16, 16), (255, 255, 255))
    buffer = BytesIO()
    image.save(buffer, format="PDF")
    return buffer.getvalue()


def upload_image(client: TestClient, filename: str = "sample.png", format_name: str = "PNG") -> dict:
    response = client.post(
        "/api/files/upload",
        files={"file": (filename, make_image(format_name), "image/png")},
    )
    assert response.status_code == 200
    return response.json()


def upload_pdf(client: TestClient, filename: str = "sample.pdf") -> dict:
    response = client.post(
        "/api/files/upload",
        files={"file": (filename, make_pdf(), "application/pdf")},
    )
    assert response.status_code == 200
    return response.json()


def upload_image_batch(client: TestClient) -> dict:
    response = client.post(
        "/api/files/upload-batch",
        files=[
            ("files", ("first.png", make_image("PNG"), "image/png")),
            ("files", ("second.jpg", make_image("JPEG"), "image/jpeg")),
        ],
    )
    assert response.status_code == 200
    return response.json()


def create_conversion(client: TestClient, file_id: str, target_format: str = "jpg") -> dict:
    response = client.post(
        "/api/conversions",
        json={"file_id": file_id, "target_format": target_format},
    )
    assert response.status_code == 200
    return response.json()


def assert_png_preview(response) -> None:
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert response.content.startswith(b"\x89PNG")


def test_upload_image_returns_detected_format_targets_and_expiry(client: TestClient) -> None:
    payload = upload_image(client)

    assert payload["original_name"] == "sample.png"
    assert payload["source_format"] == "png"
    assert payload["targets"] == ["jpg", "pdf", "webp"]
    assert payload["created_at"]
    assert payload["expires_at"]
    assert payload["preview_url"] == f"/api/files/{payload['id']}/preview"
    assert db.get_stored_file(payload["id"]) is not None


def test_image_preview_returns_png(client: TestClient) -> None:
    payload = upload_image(client)

    response = client.get(payload["preview_url"])

    assert_png_preview(response)


def test_upload_rejects_unsupported_extension(client: TestClient) -> None:
    response = client.post(
        "/api/files/upload",
        files={"file": ("sample.txt", b"not an image", "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "当前仅支持 jpg、png、webp、pdf 文件"


def test_upload_pdf_returns_pdf_targets(client: TestClient) -> None:
    payload = upload_pdf(client)

    assert payload["original_name"] == "sample.pdf"
    assert payload["source_format"] == "pdf"
    assert payload["targets"] == ["jpg", "png"]


def test_pdf_preview_returns_first_page_png(client: TestClient) -> None:
    payload = upload_pdf(client)

    response = client.get(payload["preview_url"])

    assert_png_preview(response)


def test_upload_image_batch_returns_pdf_target(client: TestClient) -> None:
    payload = upload_image_batch(client)

    assert payload["original_name"] == "merged_images"
    assert payload["source_format"] == "images"
    assert payload["targets"] == ["pdf"]
    assert Path(payload["path"]).exists()


def test_image_batch_preview_returns_contact_sheet_png(client: TestClient) -> None:
    payload = upload_image_batch(client)

    response = client.get(payload["preview_url"])

    assert_png_preview(response)


def test_upload_image_batch_requires_multiple_files(client: TestClient) -> None:
    response = client.post(
        "/api/files/upload-batch",
        files=[("files", ("single.png", make_image("PNG"), "image/png"))],
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "请至少选择 2 个图片文件"


def test_upload_image_batch_rejects_pdf(client: TestClient) -> None:
    response = client.post(
        "/api/files/upload-batch",
        files=[
            ("files", ("first.png", make_image("PNG"), "image/png")),
            ("files", ("sample.pdf", make_pdf(), "application/pdf")),
        ],
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "批量合并仅支持 jpg、png、webp 图片文件"


def test_create_conversion_persists_task_and_downloads_result(client: TestClient) -> None:
    uploaded = upload_image(client)

    task = create_conversion(client, uploaded["id"])

    assert task["status"] == "pending"
    assert task["source"]["original_name"] == "sample.png"
    assert db.get_conversion_task(task["id"]) is not None

    status_response = client.get(f"/api/conversions/{task['id']}")
    assert status_response.status_code == 200
    completed = status_response.json()
    assert completed["status"] == "success"
    assert completed["output_name"] == "sample.jpg"
    assert Path(completed["output_path"]).exists()
    assert completed["created_at"]
    assert completed["updated_at"]

    download_response = client.get(f"/api/conversions/{task['id']}/download")
    assert download_response.status_code == 200
    assert download_response.content


def test_image_to_pdf_conversion(client: TestClient) -> None:
    uploaded = upload_image(client)
    task = create_conversion(client, uploaded["id"], "pdf")

    completed = client.get(f"/api/conversions/{task['id']}").json()

    assert completed["status"] == "success"
    assert completed["output_name"] == "sample.pdf"
    output_path = Path(completed["output_path"])
    assert output_path.exists()
    assert output_path.read_bytes().startswith(b"%PDF-")


def test_pdf_to_png_conversion_downloads_zip(client: TestClient) -> None:
    uploaded = upload_pdf(client)
    task = create_conversion(client, uploaded["id"], "png")

    completed = client.get(f"/api/conversions/{task['id']}").json()

    assert completed["status"] == "success"
    assert completed["output_name"] == "sample_png.zip"
    output_path = Path(completed["output_path"])
    assert output_path.exists()

    with ZipFile(output_path) as archive:
        names = archive.namelist()
        assert names == ["sample_page_001.png"]
        assert archive.read(names[0]).startswith(b"\x89PNG")


def test_image_batch_to_pdf_conversion(client: TestClient) -> None:
    uploaded = upload_image_batch(client)
    task = create_conversion(client, uploaded["id"], "pdf")

    completed = client.get(f"/api/conversions/{task['id']}").json()

    assert completed["status"] == "success"
    assert completed["output_name"] == "merged_images.pdf"
    output_path = Path(completed["output_path"])
    assert output_path.exists()
    assert output_path.read_bytes().startswith(b"%PDF-")

    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(output_path)
    try:
        assert len(document) == 2
    finally:
        close = getattr(document, "close", None)
        if close:
            close()


def test_unsupported_conversion_returns_400(client: TestClient) -> None:
    uploaded = upload_pdf(client)

    response = client.post(
        "/api/conversions",
        json={"file_id": uploaded["id"], "target_format": "webp"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "不支持该转换"


def test_task_can_be_queried_after_new_test_client(client: TestClient) -> None:
    uploaded = upload_image(client)
    task = create_conversion(client, uploaded["id"])

    with TestClient(main.app) as another_client:
        response = another_client.get(f"/api/conversions/{task['id']}")

    assert response.status_code == 200
    assert response.json()["id"] == task["id"]


def test_create_conversion_rejects_same_format(client: TestClient) -> None:
    uploaded = upload_image(client)

    response = client.post(
        "/api/conversions",
        json={"file_id": uploaded["id"], "target_format": "png"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "目标格式不能与源格式相同"


def test_download_missing_output_returns_404(client: TestClient) -> None:
    uploaded = upload_image(client)
    task = create_conversion(client, uploaded["id"])
    completed = client.get(f"/api/conversions/{task['id']}").json()

    Path(completed["output_path"]).unlink()

    response = client.get(f"/api/conversions/{task['id']}/download")

    assert response.status_code == 404
    assert response.json()["detail"] == "结果文件不存在或已清理"


def test_delete_file_removes_source_preview_output_and_tasks(client: TestClient) -> None:
    uploaded = upload_image(client)
    preview_response = client.get(uploaded["preview_url"])
    assert_png_preview(preview_response)
    preview_file = main.PREVIEW_DIR / f"{uploaded['id']}.png"
    assert preview_file.exists()

    task = create_conversion(client, uploaded["id"])
    completed = client.get(f"/api/conversions/{task['id']}").json()
    stored = db.get_stored_file(uploaded["id"])
    assert stored is not None

    response = client.delete(f"/api/files/{uploaded['id']}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["deleted"] is True
    assert payload["removed_uploads"] == 1
    assert payload["removed_outputs"] == 1
    assert payload["removed_previews"] == 1
    assert db.get_stored_file(uploaded["id"]) is None
    assert db.get_conversion_task(task["id"]) is None
    assert not Path(stored.path).exists()
    assert not Path(completed["output_path"]).exists()
    assert not preview_file.exists()
    assert client.get(uploaded["preview_url"]).status_code == 404
    assert client.get(f"/api/conversions/{task['id']}").status_code == 404


def test_delete_image_batch_removes_manifest_and_bundled_files(client: TestClient) -> None:
    uploaded = upload_image_batch(client)
    preview_response = client.get(uploaded["preview_url"])
    assert_png_preview(preview_response)
    task = create_conversion(client, uploaded["id"], "pdf")
    completed = client.get(f"/api/conversions/{task['id']}").json()
    stored = db.get_stored_file(uploaded["id"])
    assert stored is not None

    import json

    manifest_path = Path(stored.path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    bundled_paths = [Path(item["path"]) for item in manifest["files"]]

    response = client.delete(f"/api/files/{uploaded['id']}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["removed_uploads"] == 3
    assert payload["removed_outputs"] == 1
    assert payload["removed_previews"] == 1
    assert db.get_stored_file(uploaded["id"]) is None
    assert not manifest_path.exists()
    assert all(not path.exists() for path in bundled_paths)
    assert not Path(completed["output_path"]).exists()


def test_delete_missing_file_returns_404(client: TestClient) -> None:
    response = client.delete("/api/files/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "文件不存在或已过期"


def test_cleanup_removes_expired_files_and_records(client: TestClient) -> None:
    uploaded = upload_image(client)
    preview_response = client.get(uploaded["preview_url"])
    assert_png_preview(preview_response)
    preview_file = main.PREVIEW_DIR / f"{uploaded['id']}.png"
    assert preview_file.exists()

    task = create_conversion(client, uploaded["id"])
    stored = db.get_stored_file(uploaded["id"])
    completed = client.get(f"/api/conversions/{task['id']}").json()
    assert stored is not None

    expired_at = db.isoformat(db.utc_now() - timedelta(seconds=1))
    with db.connect() as connection:
        connection.execute(
            "UPDATE stored_files SET expires_at = ? WHERE id = ?",
            (expired_at, uploaded["id"]),
        )

    result = main.cleanup_expired_files()

    assert result["expired_files"] == 1
    assert result["removed_uploads"] == 1
    assert result["removed_outputs"] == 1
    assert db.get_stored_file(uploaded["id"]) is None
    assert db.get_conversion_task(task["id"]) is None
    assert not Path(stored.path).exists()
    assert not Path(completed["output_path"]).exists()
    assert not preview_file.exists()


def test_cleanup_removes_expired_image_batch_files(client: TestClient) -> None:
    uploaded = upload_image_batch(client)
    task = create_conversion(client, uploaded["id"], "pdf")
    stored = db.get_stored_file(uploaded["id"])
    completed = client.get(f"/api/conversions/{task['id']}").json()
    assert stored is not None

    import json

    manifest_path = Path(stored.path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    bundled_paths = [Path(item["path"]) for item in manifest["files"]]
    expired_at = db.isoformat(db.utc_now() - timedelta(seconds=1))
    with db.connect() as connection:
        connection.execute(
            "UPDATE stored_files SET expires_at = ? WHERE id = ?",
            (expired_at, uploaded["id"]),
        )

    result = main.cleanup_expired_files()

    assert result["expired_files"] == 1
    assert result["removed_uploads"] == 3
    assert result["removed_outputs"] == 1
    assert db.get_stored_file(uploaded["id"]) is None
    assert db.get_conversion_task(task["id"]) is None
    assert not manifest_path.exists()
    assert all(not path.exists() for path in bundled_paths)
    assert not Path(completed["output_path"]).exists()


def test_missing_task_returns_404(client: TestClient) -> None:
    response = client.get("/api/conversions/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "任务不存在"
