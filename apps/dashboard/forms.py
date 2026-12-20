from django import forms
from django.contrib.auth import get_user_model
from django.db.models import F, Value
from django.db.models.functions import Coalesce, Concat, Lower, NullIf, Trim

from apps.notifications.models import Advisory
from apps.notifications.services import (
    ADVISORY_MESSAGE_ERROR,
    ADVISORY_WARD_ERROR,
)
from apps.reports.services import (
    ASSIGNMENT_TECHNICIAN_ERROR,
    REJECTION_REASON_ERROR,
    REPAIR_NOTE_ERROR,
)
from apps.waterpoints.models import Ward, WaterPoint
from apps.waterpoints.services import (
    WATERPOINT_NAME_ERROR,
    WATERPOINT_WARD_ERROR,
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


class AdvisoryForm(forms.ModelForm):
    """Create or edit a ward shortage advisory."""

    class Meta:
        model = Advisory
        fields = ("ward", "message")
        labels = {
            "ward": "Ward",
            "message": "Advisory message",
        }
        help_texts = {
            "ward": "Choose the ward this public notice applies to.",
            "message": (
                "Describe the shortage or service notice. You may name "
                "Misufini when the notice applies only to that locality."
            ),
        }
        widgets = {
            "message": forms.Textarea(attrs={"rows": 5}),
        }
        error_messages = {
            "ward": {
                "required": ADVISORY_WARD_ERROR,
                "invalid_choice": ADVISORY_WARD_ERROR,
            },
            "message": {
                "required": ADVISORY_MESSAGE_ERROR,
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ward"].queryset = Ward.objects.order_by("name")
        self.fields["ward"].empty_label = "Select a ward"

    def clean_message(self):
        message = self.cleaned_data["message"].strip()
        if not message:
            raise forms.ValidationError(ADVISORY_MESSAGE_ERROR)
        return message


class WaterPointForm(forms.ModelForm):
    """Create or edit a water point without exposing derived status."""

    class Meta:
        model = WaterPoint
        fields = (
            "name",
            "ward",
            "latitude",
            "longitude",
            "is_active",
            "photo",
        )
        labels = {
            "name": "Water point name",
            "ward": "Ward",
            "latitude": "Latitude",
            "longitude": "Longitude",
            "is_active": "Active",
            "photo": "Photo",
        }
        help_texts = {
            "ward": "Choose the ward containing this water point.",
            "latitude": (
                "Decimal degrees between -90 and 90 (Y coordinate)."
            ),
            "longitude": (
                "Decimal degrees between -180 and 180 (X coordinate)."
            ),
            "is_active": (
                "Active points appear on public pages and accept new reports. "
                "Inactive points preserve their reports and history."
            ),
            "photo": (
                "Optional JPEG, PNG or WebP image up to 5 MB. "
                "Images are validated by their content."
            ),
        }
        widgets = {
            "latitude": forms.NumberInput(attrs={"step": "0.000001"}),
            "longitude": forms.NumberInput(attrs={"step": "0.000001"}),
        }
        error_messages = {
            "name": {
                "required": WATERPOINT_NAME_ERROR,
            },
            "ward": {
                "required": WATERPOINT_WARD_ERROR,
                "invalid_choice": WATERPOINT_WARD_ERROR,
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ward"].queryset = Ward.objects.order_by("name")
        self.fields["ward"].empty_label = "Select a ward"

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError(WATERPOINT_NAME_ERROR)
        return name
