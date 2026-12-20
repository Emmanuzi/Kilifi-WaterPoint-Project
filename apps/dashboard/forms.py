from django import forms
from django.contrib.auth import get_user_model
from django.db.models import F, Value
from django.db.models.functions import Coalesce, Concat, Lower, NullIf, Trim

from apps.reports.services import (
    ASSIGNMENT_TECHNICIAN_ERROR,
    REJECTION_REASON_ERROR,
    REPAIR_NOTE_ERROR,
)


class RejectReportForm(forms.Form):
    """Collect the required reason for rejecting a report."""

    reason = forms.CharField(
        label="Reason for rejection",
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": REJECTION_REASON_ERROR},
    )


class RepairNoteForm(forms.Form):
    """Collect the required repair note when resolving a job."""

    note = forms.CharField(
        label="Repair note",
        widget=forms.Textarea(attrs={"rows": 4}),
        error_messages={"required": REPAIR_NOTE_ERROR},
    )


def active_technician_queryset():
    """Return active technicians ordered by display name."""
    User = get_user_model()
    display_name = Coalesce(
        NullIf(Trim(Concat("first_name", Value(" "), "last_name")), Value("")),
        F("username"),
    )
    return (
        User.objects.filter(
            role=User.Role.TECHNICIAN,
            is_active=True,
            is_superuser=False,
        )
        .annotate(display_name=Lower(display_name))
        .order_by("display_name", "pk")
    )


class TechnicianChoiceField(forms.ModelChoiceField):
    """Display technicians by full name, falling back to username."""

    def label_from_instance(self, obj):
        return obj.get_full_name() or obj.username


class AssignTechnicianForm(forms.Form):
    """Choose an active technician to assign to a report."""

    technician = TechnicianChoiceField(
        label="Technician",
        queryset=get_user_model().objects.none(),
        empty_label="Select a technician",
        error_messages={
            "required": ASSIGNMENT_TECHNICIAN_ERROR,
            "invalid_choice": ASSIGNMENT_TECHNICIAN_ERROR,
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["technician"].queryset = active_technician_queryset()
