from __future__ import annotations

from pathlib import Path

from PIL import Image, UnidentifiedImageError

from app.converters.types import ConversionResult


SUPPORTED_IMAGE_FORMATS = {"jpg", "jpeg", "png", "webp"}
OUTPUT_IMAGE_FORMATS = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP"}


def normalize_format(value: str) -> str:
    lowered = value.lower().lstrip(".")
    return "jpg" if lowered == "jpeg" else lowered


def allowed_targets(source_format: str) -> list[str]:
    normalized = normalize_format(source_format)
    return sorted(fmt for fmt in OUTPUT_IMAGE_FORMATS if fmt != normalized)


def detect_image_format(path: Path, fallback: str) -> str:
    try:
        with Image.open(path) as image:
            detected = normalize_format(image.format or fallback)
            image.verify()
    except UnidentifiedImageError:
        raise

    return detected


def convert_image_file(
    source_path: Path,
    original_name: str,
    target_format: str,
    task_id: str,
    output_dir: Path,
) -> ConversionResult:
    normalized_target = normalize_format(target_format)
    if normalized_target not in OUTPUT_IMAGE_FORMATS:
        raise ValueError("Unsupported image output format")

    output_name = f"{Path(original_name).stem or task_id}.{normalized_target}"
    output_path = output_dir / f"{task_id}.{normalized_target}"

    with Image.open(source_path) as image:
        converted = image
        if normalized_target == "jpg" and image.mode in {"RGBA", "LA", "P"}:
            converted = image.convert("RGBA")
            background = Image.new("RGB", image.size, (255, 255, 255))
            background.paste(converted, mask=converted.getchannel("A"))
            converted = background
        elif normalized_target == "jpg":
            converted = image.convert("RGB")

        converted.save(output_path, OUTPUT_IMAGE_FORMATS[normalized_target])

    return ConversionResult(output_name=output_name, output_path=output_path)
