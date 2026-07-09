from __future__ import annotations

from pathlib import Path

from PIL import UnidentifiedImageError

from app.converters.image import (
    OUTPUT_IMAGE_FORMATS,
    SUPPORTED_IMAGE_FORMATS,
    convert_image_file,
    detect_image_format,
    normalize_format,
)
from app.converters.pdf import (
    IMAGE_BUNDLE_FORMAT,
    PDF_FORMAT,
    image_to_pdf,
    images_to_pdf,
    is_pdf_file,
    pdf_to_images_zip,
)
from app.converters.types import ConversionResult


IMAGE_SOURCE_FORMATS = {"jpg", "png", "webp"}
SUPPORTED_SOURCE_FORMATS = IMAGE_SOURCE_FORMATS | {PDF_FORMAT, IMAGE_BUNDLE_FORMAT}
TARGETS_BY_SOURCE = {
    "jpg": ["pdf", "png", "webp"],
    "png": ["jpg", "pdf", "webp"],
    "webp": ["jpg", "pdf", "png"],
    "pdf": ["jpg", "png"],
    "images": ["pdf"],
}


def supported_extensions() -> set[str]:
    return SUPPORTED_IMAGE_FORMATS | {PDF_FORMAT}


def allowed_targets(source_format: str) -> list[str]:
    return TARGETS_BY_SOURCE.get(normalize_format(source_format), [])


def is_supported_conversion(source_format: str, target_format: str) -> bool:
    return normalize_format(target_format) in allowed_targets(source_format)


def detect_format(path: Path, suffix: str) -> str:
    normalized_suffix = normalize_format(suffix)
    if normalized_suffix == PDF_FORMAT:
        if is_pdf_file(path):
            return PDF_FORMAT
        raise ValueError("Invalid PDF file")

    if normalized_suffix not in SUPPORTED_IMAGE_FORMATS:
        raise ValueError("Unsupported file format")

    try:
        detected = detect_image_format(path, normalized_suffix)
    except UnidentifiedImageError:
        raise

    normalized_detected = normalize_format(detected)
    if normalized_detected not in IMAGE_SOURCE_FORMATS:
        raise ValueError("Unsupported image format")
    return normalized_detected


def convert_file(
    source_path: Path,
    source_format: str,
    original_name: str,
    target_format: str,
    task_id: str,
    output_dir: Path,
) -> ConversionResult:
    normalized_source = normalize_format(source_format)
    normalized_target = normalize_format(target_format)

    if not is_supported_conversion(normalized_source, normalized_target):
        raise ValueError("Unsupported conversion")

    if normalized_source in IMAGE_SOURCE_FORMATS and normalized_target in OUTPUT_IMAGE_FORMATS:
        return convert_image_file(source_path, original_name, normalized_target, task_id, output_dir)

    if normalized_source in IMAGE_SOURCE_FORMATS and normalized_target == PDF_FORMAT:
        return image_to_pdf(source_path, original_name, task_id, output_dir)

    if normalized_source == IMAGE_BUNDLE_FORMAT and normalized_target == PDF_FORMAT:
        return images_to_pdf(source_path, original_name, task_id, output_dir)

    if normalized_source == PDF_FORMAT and normalized_target in OUTPUT_IMAGE_FORMATS:
        return pdf_to_images_zip(source_path, original_name, normalized_target, task_id, output_dir)

    raise ValueError("Unsupported conversion")
