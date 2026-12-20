"""Service functions for fault reports."""

import re
import secrets

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.waterpoints.models import WaterPoint

from .models import Assignment, Report, ReportUpdate

KENYAN_MOBILE_NUMBER_RE = re.compile(r"^(?:\+254|0)([17]\d{8})$")
KENYAN_PHONE_ERROR = (
    "Enter a Kenyan mobile number in the format +2547XXXXXXXX, "
    "+2541XXXXXXXX, 07XXXXXXXX or 01XXXXXXXX."
)
REFERENCE_PREFIX = "KWP-"
REFERENCE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
REFERENCE_LENGTH = 8
REFERENCE_MAX_ATTEMPTS = 5
REFERENCE_ERROR = "Could not create a unique report reference. Please try again."
REPORT_REFERENCE_RE = re.compile(
    rf"^{re.escape(REFERENCE_PREFIX)}[{REFERENCE_ALPHABET}]{{{REFERENCE_LENGTH}}}$"
)


TRACKING_ERROR = (
    "No matching report was found. Check the reference and phone number and try again."
)

ALLOWED_TRANSITIONS = {
    Report.Status.REPORTED: {Report.Status.VERIFIED, Report.Status.REJECTED},
    Report.Status.VERIFIED: {Report.Status.ASSIGNED},
    Report.Status.ASSIGNED: {Report.Status.IN_PROGRESS},
    Report.Status.IN_PROGRESS: {Report.Status.RESOLVED},
    Report.Status.RESOLVED: {Report.Status.CLOSED},
    Report.Status.CLOSED: set(),
    Report.Status.REJECTED: set(),
}
ADMINISTRATOR_TRANSITIONS = {
    (Report.Status.REPORTED, Report.Status.VERIFIED),
    (Report.Status.REPORTED, Report.Status.REJECTED),
    (Report.Status.VERIFIED, Report.Status.ASSIGNED),
    (Report.Status.RESOLVED, Report.Status.CLOSED),
}
TECHNICIAN_TRANSITIONS = {
    (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS),
    (Report.Status.IN_PROGRESS, Report.Status.RESOLVED),
}
FAULTY_REPORT_STATUSES = {
    Report.Status.VERIFIED,
    Report.Status.ASSIGNED,
    Report.Status.IN_PROGRESS,
    Report.Status.RESOLVED,
}
TRANSITION_ERROR = "This status change is not allowed."
REPORT_STATE_ERROR = "Only a saved report can change status."
ACTOR_ERROR = (
    "You must be a signed-in, active staff member to change a report status."
)
ADMINISTRATOR_ERROR = "Only an administrator can perform this action."
TECHNICIAN_ERROR = "Only the assigned technician can perform this action."
REJECTION_REASON_ERROR = "Enter a reason for rejecting the report."
REPAIR_NOTE_ERROR = "Enter a repair note when resolving a report."
ASSIGNMENT_REPORT_STATE_ERROR = "Only a saved report can be assigned."
ASSIGNMENT_STATUS_ERROR = (
    "Only verified or assigned reports can be assigned to a technician."
)
ASSIGNMENT_TECHNICIAN_ERROR = (
    "Select an active technician with the technician role."
)


def normalize_kenyan_phone(value):
    """Return a Kenyan mobile number in canonical E.164 form."""
    if not isinstance(value, str):
        raise ValidationError(KENYAN_PHONE_ERROR)

    match = KENYAN_MOBILE_NUMBER_RE.fullmatch(value.strip())
    if match is None:
        raise ValidationError(KENYAN_PHONE_ERROR)

    return "+254" + match.group(1)


def generate_report_reference():
    """Return a non-guessable report reference without look-alike characters."""
    suffix = "".join(
        secrets.choice(REFERENCE_ALPHABET) for _ in range(REFERENCE_LENGTH)
    )
    return REFERENCE_PREFIX + suffix


def create_report(
    *,
    water_point,
    category,
    description,
    reporter_phone,
    photo=None,
):
    """Create a reported fault report and its initial history row atomically."""
    if water_point is None or not getattr(water_point, "is_active", False):
        raise ValidationError(
            {"water_point": "Select an active water point."}
        )
    if not isinstance(description, str) or not description.strip():
        raise ValidationError({"description": "Enter a description."})

    description = description.strip()
    reporter_phone = normalize_kenyan_phone(reporter_phone)
    last_error = None

    for _ in range(REFERENCE_MAX_ATTEMPTS):
        report = Report(
            reference=generate_report_reference(),
            water_point=water_point,
            category=category,
            description=description,
            photo=photo,
            reporter_phone=reporter_phone,
            status=Report.Status.REPORTED,
        )

        try:
            with transaction.atomic():
                report.full_clean(validate_unique=False)
                report.save()
                ReportUpdate.objects.create(
                    report=report,
                    from_status="",
                    to_status=Report.Status.REPORTED,
                    changed_by=None,
                    note="",
                )
            return report
        except IntegrityError as exc:
            last_error = exc

    raise ValidationError(REFERENCE_ERROR) from last_error


def get_report_for_tracking(*, reference, reporter_phone):
    """Return a report only when reference and normalized phone both match."""
    if not isinstance(reference, str):
        return None

    normalized_reference = reference.strip().upper()
    if REPORT_REFERENCE_RE.fullmatch(normalized_reference) is None:
        return None

    try:
        normalized_phone = normalize_kenyan_phone(reporter_phone)
    except ValidationError:
        return None

    return (
        Report.objects.select_related("water_point")
        .prefetch_related("updates")
        .filter(
            reference=normalized_reference,
            reporter_phone=normalized_phone,
        )
        .first()
    )


def reconcile_water_point_status(water_point):
    """Reconcile a water point's status from all linked reports per FR-08."""
    if water_point is None or getattr(water_point, "pk", None) is None:
        raise ValidationError("Only a saved water point can be reconciled.")

    has_fault = Report.objects.filter(
        water_point=water_point,
        status__in=FAULTY_REPORT_STATUSES,
    ).exists()
    new_status = (
        WaterPoint.Status.FAULTY if has_fault else WaterPoint.Status.WORKING
    )
    if water_point.status != new_status:
        water_point.status = new_status
        water_point.save(update_fields=["status", "updated_at"])
    return water_point


def _validate_transition_actor(actor):
    if (
        actor is None
        or getattr(actor, "pk", None) is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
        or getattr(getattr(actor, "_state", None), "adding", True)
        or not (
            getattr(actor, "is_administrator", False)
            or getattr(actor, "is_technician", False)
        )
    ):
        raise ValidationError(ACTOR_ERROR)


def _require_administrator(actor):
    if not getattr(actor, "is_administrator", False):
        raise ValidationError(ADMINISTRATOR_ERROR)


def _require_assigned_technician(report, actor):
    assignment = (
        Assignment.objects.filter(report=report)
        .order_by("-assigned_at", "-id")
        .first()
    )
    if (
        not getattr(actor, "is_technician", False)
        or assignment is None
        or assignment.technician_id != actor.pk
    ):
        raise ValidationError(TECHNICIAN_ERROR)


def transition_report(
    report,
    to_status,
    *,
    actor,
    note="",
    rejection_reason="",
):
    """Apply an allowed report status transition with role checks atomically."""
    if (
        not isinstance(report, Report)
        or report.pk is None
        or getattr(report._state, "adding", True)
    ):
        raise ValidationError(REPORT_STATE_ERROR)

    if not isinstance(to_status, str) or to_status not in ALLOWED_TRANSITIONS:
        raise ValidationError(TRANSITION_ERROR)

    from_status = report.status
    if (
        from_status not in ALLOWED_TRANSITIONS
        or to_status not in ALLOWED_TRANSITIONS[from_status]
    ):
        raise ValidationError(TRANSITION_ERROR)

    _validate_transition_actor(actor)

    transition = (from_status, to_status)
    if transition in ADMINISTRATOR_TRANSITIONS:
        _require_administrator(actor)
    elif transition in TECHNICIAN_TRANSITIONS:
        _require_assigned_technician(report, actor)
    else:
        raise ValidationError(TRANSITION_ERROR)

    cleaned_rejection_reason = ""
    history_note = note.strip() if isinstance(note, str) else ""
    if transition == (Report.Status.REPORTED, Report.Status.REJECTED):
        if not isinstance(rejection_reason, str) or not rejection_reason.strip():
            raise ValidationError({"rejection_reason": REJECTION_REASON_ERROR})
        cleaned_rejection_reason = rejection_reason.strip()
        history_note = cleaned_rejection_reason

    if transition == (Report.Status.IN_PROGRESS, Report.Status.RESOLVED):
        if not isinstance(note, str) or not note.strip():
            raise ValidationError({"note": REPAIR_NOTE_ERROR})
        history_note = note.strip()

    with transaction.atomic():
        report.status = to_status
        update_fields = ["status", "updated_at"]
        if cleaned_rejection_reason:
            report.rejection_reason = cleaned_rejection_reason
            update_fields.append("rejection_reason")
        report.save(update_fields=update_fields)
        ReportUpdate.objects.create(
            report=report,
            from_status=from_status,
            to_status=to_status,
            changed_by=actor,
            note=history_note,
        )
        if (
            from_status in FAULTY_REPORT_STATUSES
            or to_status in FAULTY_REPORT_STATUSES
        ):
            reconcile_water_point_status(report.water_point)

    return report


def _validate_assignment_technician(technician):
    if (
        technician is None
        or getattr(technician, "pk", None) is None
        or not getattr(technician, "is_authenticated", False)
        or not getattr(technician, "is_active", False)
        or getattr(getattr(technician, "_state", None), "adding", True)
        or not getattr(technician, "is_technician", False)
        or getattr(technician, "is_superuser", False)
    ):
        raise ValidationError(ASSIGNMENT_TECHNICIAN_ERROR)


def assign_report(report, technician, *, assigned_by):
    """Assign or reassign an active technician to a verified/assigned report."""
    if (
        not isinstance(report, Report)
        or report.pk is None
        or getattr(report._state, "adding", True)
    ):
        raise ValidationError(ASSIGNMENT_REPORT_STATE_ERROR)

    if report.status not in (
        Report.Status.VERIFIED,
        Report.Status.ASSIGNED,
    ):
        raise ValidationError(ASSIGNMENT_STATUS_ERROR)

    _validate_transition_actor(assigned_by)
    _require_administrator(assigned_by)
    _validate_assignment_technician(technician)

    with transaction.atomic():
        assignment = Assignment.objects.create(
            report=report,
            technician=technician,
            assigned_by=assigned_by,
        )
        if report.status == Report.Status.VERIFIED:
            transition_report(
                report,
                Report.Status.ASSIGNED,
                actor=assigned_by,
            )

    return assignment
