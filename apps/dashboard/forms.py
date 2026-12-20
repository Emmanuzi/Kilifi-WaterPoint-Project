from django import forms

from apps.reports.services import REJECTION_REASON_ERROR


class RejectReportForm(forms.Form):
    """Collect the required reason for rejecting a report."""

    reason = forms.CharField(
        label="Reason for rejection",
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": REJECTION_REASON_ERROR},
    )
