"""Service functions for fault reports."""

import re

from django.core.exceptions import ValidationError

KENYAN_MOBILE_NUMBER_RE = re.compile(r"^(?:\+254|0)([17]\d{8})$")
KENYAN_PHONE_ERROR = (
    "Enter a Kenyan mobile number in the format +2547XXXXXXXX, "
    "+2541XXXXXXXX, 07XXXXXXXX or 01XXXXXXXX."
)


def normalize_kenyan_phone(value):
    """Return a Kenyan mobile number in canonical E.164 form."""
    if not isinstance(value, str):
        raise ValidationError(KENYAN_PHONE_ERROR)

    match = KENYAN_MOBILE_NUMBER_RE.fullmatch(value.strip())
    if match is None:
        raise ValidationError(KENYAN_PHONE_ERROR)

    return "+254" + match.group(1)
