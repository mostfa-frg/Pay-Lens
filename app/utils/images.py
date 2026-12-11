"""Accept only valid images, normalize and remove EXIF metadata before sending."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


class InvalidReceiptImage(ValueError):
    pass


def normalize_receipt_image(raw: bytes, max_bytes: int) -> tuple[bytes, str]:
    if not raw or len(raw) > max_bytes:
        raise InvalidReceiptImage("Image is empty or exceeds the upload limit")
    try:
        with Image.open(BytesIO(raw)) as im:
            if im.format not in ALLOWED_FORMATS:
                raise InvalidReceiptImage(
                    "Only JPEG, PNG, or WebP images are supported"
                )
            # Reject image decompression bombs and extreme dimensions.
            if im.width * im.height > 25_000_000:
                raise InvalidReceiptImage("Image dimensions are too large")
            transposed = ImageOps.exif_transpose(im)
            rgb = transposed.convert("RGB")
            buf = BytesIO()
            rgb.save(buf, format="JPEG", quality=90)
            normalized = buf.getvalue()
            if len(normalized) > max_bytes:
                raise InvalidReceiptImage("Normalized image exceeds upload limit")
            return normalized, "image/jpeg"
    except (
        ValueError,
        SyntaxError,
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
    ) as exc:
        raise InvalidReceiptImage("Invalid image file") from exc
