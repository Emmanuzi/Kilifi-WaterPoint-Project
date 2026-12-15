from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError

MAX_PHOTO_SIZE = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 24_000_000
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


def validate_photo(uploaded_file):
    """Validate a photo by its content, not its filename or client MIME type."""
    if uploaded_file.size > MAX_PHOTO_SIZE:
        raise ValidationError("Photo must be 5 MB or smaller.")

    try:
        with Image.open(uploaded_file) as image:
            image_format = image.format
            width, height = image.size
            image.verify()
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
        ValueError,
    ):
        raise ValidationError("Upload a valid JPEG, PNG or WebP image.")
    finally:
        uploaded_file.seek(0)

    if image_format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("Upload a JPEG, PNG or WebP image.")
    if width * height > MAX_IMAGE_PIXELS:
        raise ValidationError("Photo dimensions are too large.")
