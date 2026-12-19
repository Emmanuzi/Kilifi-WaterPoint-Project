from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from apps.accounts.models import KENYAN_PHONE_VALIDATOR

from .services import normalize_kenyan_phone


class NormalizeKenyanPhoneTests(SimpleTestCase):
    def test_normalizes_supported_formats_to_e164(self):
        cases = (
            ("0712345678", "+254712345678"),
            ("0112345678", "+254112345678"),
            ("+254712345678", "+254712345678"),
            ("+254112345678", "+254112345678"),
        )

        for phone, expected in cases:
            with self.subTest(phone=phone):
                self.assertEqual(normalize_kenyan_phone(phone), expected)

    def test_is_idempotent(self):
        for phone in (
            "0712345678",
            "0112345678",
            "+254712345678",
            "+254112345678",
        ):
            with self.subTest(phone=phone):
                normalized = normalize_kenyan_phone(phone)
                self.assertEqual(
                    normalize_kenyan_phone(normalized),
                    normalized,
                )

    def test_strips_surrounding_whitespace(self):
        self.assertEqual(
            normalize_kenyan_phone("  0712345678 \t"),
            "+254712345678",
        )

    def test_normalized_values_pass_the_model_validator(self):
        for phone in (
            "0712345678",
            "0112345678",
            "+254712345678",
            "+254112345678",
        ):
            with self.subTest(phone=phone):
                normalized = normalize_kenyan_phone(phone)
                KENYAN_PHONE_VALIDATOR(normalized)

    def test_rejects_invalid_values(self):
        invalid_values = (
            None,
            712345678,
            "",
            "   ",
            "712345678",
            "254712345678",
            "+25471234567",
            "+2547123456789",
            "071234567",
            "07123456789",
            "0812345678",
            "0212345678",
            "+254812345678",
            "07123abc78",
            "+254 712345678",
            "07-1234-5678",
        )

        for value in invalid_values:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    normalize_kenyan_phone(value)

    def test_error_message_documents_supported_formats(self):
        with self.assertRaisesMessage(
            ValidationError,
            "Enter a Kenyan mobile number in the format",
        ):
            normalize_kenyan_phone("12345")
