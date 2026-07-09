from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageOps

from app.converters.pdf import IMAGE_BUNDLE_FORMAT, PDF_FORMAT
from app.converters.registry import IMAGE_SOURCE_FORMATS


PREVIEW_SIZE = (480, 360)


def _fit_on_canvas(image: Image.Image, size: tuple[int, int] = PREVIEW_SIZE) -> Image.Image:
    converted = ImageOps.exif_transpose(image)
    converted.thumbnail(size, Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", size, (248, 250, 252))
    left = (size[0] - converted.width) // 2
    top = (size[1] - converted.height) // 2

    if converted.mode in {"RGBA", "LA", "P"}:
        rgba = converted.convert("RGBA")
        canvas.paste(rgba, (left, top), rgba)
    else:
        canvas.paste(converted.convert("RGB"), (left, top))

    return canvas


def _image_preview(source_path: Path) -> Image.Image:
    with Image.open(source_path) as image:
        return _fit_on_canvas(image)


def _pdf_preview(source_path: Path) -> Image.Image:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(source_path)
    try:
        if len(document) == 0:
            raise ValueError("PDF has no pages")

        page = document[0]
        try:
            bitmap = page.render(scale=1)
            image = bitmap.to_pil()
            return _fit_on_canvas(image)
        finally:
            close = getattr(page, "close", None)
            if close:
                close()
    finally:
        close = getattr(document, "close", None)
        if close:
            close()


def _image_bundle_preview(manifest_path: Path) -> Image.Image:
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    image_paths = [Path(item["path"]) for item in payload.get("files", [])[:4]]
    if not image_paths:
        raise ValueError("Image bundle is empty")

    tile_size = (220, 160)
    canvas = Image.new("RGB", PREVIEW_SIZE, (248, 250, 252))
    positions = [(16, 16), (244, 16), (16, 184), (244, 184)]

    for image_path, position in zip(image_paths, positions):
        with Image.open(image_path) as image:
            tile = _fit_on_canvas(image, tile_size)
            canvas.paste(tile, position)

    return canvas


def preview_path(file_id: str, preview_dir: Path) -> Path:
    return preview_dir / f"{file_id}.png"


def generate_preview(
    file_id: str,
    source_format: str,
    source_path: Path,
    preview_dir: Path,
) -> Path:
    if not source_path.exists():
        raise FileNotFoundError(source_path)

    preview_dir.mkdir(parents=True, exist_ok=True)
    output_path = preview_path(file_id, preview_dir)

    if source_format in IMAGE_SOURCE_FORMATS:
        preview = _image_preview(source_path)
    elif source_format == PDF_FORMAT:
        preview = _pdf_preview(source_path)
    elif source_format == IMAGE_BUNDLE_FORMAT:
        preview = _image_bundle_preview(source_path)
    else:
        raise ValueError("Unsupported preview format")

    preview.save(output_path, "PNG", optimize=True)
    preview.close()
    return output_path
