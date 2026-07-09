from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image

from app.converters.image import OUTPUT_IMAGE_FORMATS, normalize_format
from app.converters.types import ConversionResult


PDF_FORMAT = "pdf"
IMAGE_BUNDLE_FORMAT = "images"


def is_pdf_file(path: Path) -> bool:
    with path.open("rb") as source:
        return source.read(5) == b"%PDF-"


def image_to_pdf(
    source_path: Path,
    original_name: str,
    task_id: str,
    output_dir: Path,
) -> ConversionResult:
    output_name = f"{Path(original_name).stem or task_id}.pdf"
    output_path = output_dir / f"{task_id}.pdf"

    with Image.open(source_path) as image:
        converted = image
        if image.mode in {"RGBA", "LA", "P"}:
            rgba = image.convert("RGBA")
            background = Image.new("RGB", image.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.getchannel("A"))
            converted = background
        elif image.mode != "RGB":
            converted = image.convert("RGB")

        converted.save(output_path, "PDF", resolution=100.0)

    return ConversionResult(output_name=output_name, output_path=output_path)


def images_to_pdf(
    manifest_path: Path,
    original_name: str,
    task_id: str,
    output_dir: Path,
) -> ConversionResult:
    output_name = f"{Path(original_name).stem or 'merged_images'}.pdf"
    output_path = output_dir / f"{task_id}.pdf"

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    image_paths = [Path(item["path"]) for item in payload.get("files", [])]
    if not image_paths:
        raise ValueError("Image bundle is empty")

    pages: list[Image.Image] = []
    try:
        for image_path in image_paths:
            with Image.open(image_path) as image:
                if image.mode in {"RGBA", "LA", "P"}:
                    rgba = image.convert("RGBA")
                    background = Image.new("RGB", image.size, (255, 255, 255))
                    background.paste(rgba, mask=rgba.getchannel("A"))
                    pages.append(background)
                elif image.mode != "RGB":
                    pages.append(image.convert("RGB"))
                else:
                    pages.append(image.copy())

        first, rest = pages[0], pages[1:]
        first.save(output_path, "PDF", resolution=100.0, save_all=True, append_images=rest)
    finally:
        for page in pages:
            page.close()

    return ConversionResult(output_name=output_name, output_path=output_path)


def pdf_to_images_zip(
    source_path: Path,
    original_name: str,
    target_format: str,
    task_id: str,
    output_dir: Path,
) -> ConversionResult:
    normalized_target = normalize_format(target_format)
    if normalized_target not in OUTPUT_IMAGE_FORMATS:
        raise ValueError("Unsupported PDF image output format")

    import pypdfium2 as pdfium

    output_name = f"{Path(original_name).stem or task_id}_{normalized_target}.zip"
    output_path = output_dir / f"{task_id}.zip"
    pil_format = OUTPUT_IMAGE_FORMATS[normalized_target]

    document = pdfium.PdfDocument(source_path)
    try:
        with ZipFile(output_path, "w", ZIP_DEFLATED) as archive:
            for index in range(len(document)):
                page = document[index]
                try:
                    bitmap = page.render(scale=2)
                    image = bitmap.to_pil()
                    if normalized_target == "jpg":
                        image = image.convert("RGB")

                    page_name = f"{Path(original_name).stem or task_id}_page_{index + 1:03d}.{normalized_target}"
                    with archive.open(page_name, "w") as target:
                        image.save(target, pil_format)
                finally:
                    close = getattr(page, "close", None)
                    if close:
                        close()
    finally:
        close = getattr(document, "close", None)
        if close:
            close()

    return ConversionResult(output_name=output_name, output_path=output_path)
