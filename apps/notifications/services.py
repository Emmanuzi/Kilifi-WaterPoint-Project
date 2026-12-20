"""Service functions for ward shortage advisories."""

from django.core.exceptions import ValidationError

from apps.waterpoints.models import Ward

from .models import Advisory

ADVISORY_ACTOR_ERROR = "Only an active administrator can manage advisories."
ADVISORY_MESSAGE_ERROR = "Enter an advisory message."
ADVISORY_WARD_ERROR = "Select a ward for the advisory."
ADVISORY_STATE_ERROR = "Only a saved advisory can be changed."
PUBLIC_ADVISORY_WARD_NAME = "Kibarani"


def _validate_advisory_actor(actor):
    if (
        actor is None
        or getattr(actor, "pk", None) is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
        or getattr(getattr(actor, "_state", None), "adding", True)
        or not getattr(actor, "is_administrator", False)
    ):
        raise ValidationError(ADVISORY_ACTOR_ERROR)


def _validate_saved_advisory(advisory):
    if (
        not isinstance(advisory, Advisory)
        or advisory.pk is None
        or getattr(advisory._state, "adding", True)
    ):
        raise ValidationError(ADVISORY_STATE_ERROR)


def _validate_advisory_ward(ward):
    if (
        not isinstance(ward, Ward)
        or ward.pk is None
        or getattr(ward._state, "adding", True)
    ):
        raise ValidationError({"ward": ADVISORY_WARD_ERROR})


def _clean_advisory_message(message):
    if not isinstance(message, str) or not message.strip():
        raise ValidationError({"message": ADVISORY_MESSAGE_ERROR})
    return message.strip()


def create_advisory(*, ward, message, created_by):
    """Create an active advisory attributed to an active administrator."""
    _validate_advisory_actor(created_by)
    _validate_advisory_ward(ward)
    cleaned_message = _clean_advisory_message(message)

    advisory = Advisory(
        ward=ward,
        message=cleaned_message,
        created_by=created_by,
        is_active=True,
    )
    advisory.full_clean()
    advisory.save()
    return advisory


def update_advisory(advisory, *, ward, message, actor):
    """Update an advisory's ward and message without changing its creator."""
    _validate_saved_advisory(advisory)
    _validate_advisory_actor(actor)
    _validate_advisory_ward(ward)
    cleaned_message = _clean_advisory_message(message)

    advisory.ward = ward
    advisory.message = cleaned_message
    advisory.full_clean()
    advisory.save(update_fields=["ward", "message", "updated_at"])
    return advisory


def set_advisory_active(advisory, *, is_active, actor):
    """Set an advisory's explicit active state without deleting it."""
    _validate_saved_advisory(advisory)
    _validate_advisory_actor(actor)
    if not isinstance(is_active, bool):
        raise ValidationError("Invalid advisory active state.")

    if advisory.is_active != is_active:
        advisory.is_active = is_active
        advisory.save(update_fields=["is_active", "updated_at"])
    return advisory


def get_active_public_advisories():
    """Return active Kibarani Ward advisories newest first for public display."""
    return (
        Advisory.objects.select_related("ward")
        .filter(
            ward__name=PUBLIC_ADVISORY_WARD_NAME,
            is_active=True,
        )
        .order_by("-created_at", "-id")
    )
