from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import OuterRef, Prefetch, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import administrator_required, technician_required
from apps.notifications.models import Advisory
from apps.notifications.services import (
    create_advisory,
    set_advisory_active,
    update_advisory,
)
from apps.reports.models import Assignment, Report
from apps.reports.services import assign_report, transition_report
from apps.waterpoints.models import WaterPoint
from apps.waterpoints.services import (
    PHOTO_UNCHANGED,
    create_water_point,
    set_water_point_active,
    update_water_point,
)

from .forms import (
    AdvisoryForm,
    AssignTechnicianForm,
    RejectReportForm,
    RepairNoteForm,
    WaterPointForm,
)

REPORTS_PER_PAGE = 20
JOBS_PER_PAGE = 20
CURRENT_JOB_STATUSES = (
    Report.Status.ASSIGNED,
    Report.Status.IN_PROGRESS,
)


@administrator_required
def report_queue(request):
    """Render the administrator report queue with an optional status filter."""
    status_choices = Report.Status.choices
    valid_statuses = {value for value, _ in status_choices}
    raw_status = request.GET.get("status", "")
    status_filter = raw_status if raw_status in valid_statuses else ""

    reports = Report.objects.select_related(
        "water_point",
        "water_point__ward",
    )
    if status_filter:
        reports = reports.filter(status=status_filter)
    reports = reports.order_by("-created_at", "-id")

    page_obj = Paginator(reports, REPORTS_PER_PAGE).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "dashboard/report_queue.html",
        {
            "page_obj": page_obj,
            "status_filter": status_filter,
            "status_choices": status_choices,
        },
    )


def _get_report(reference):
    return get_object_or_404(
        Report.objects.select_related(
            "water_point",
            "water_point__ward",
        ).prefetch_related(
            "updates__changed_by",
            Prefetch(
                "assignments",
                queryset=Assignment.objects.select_related(
                    "technician",
                    "assigned_by",
                ),
            ),
        ),
        reference=reference,
    )


def _render_report_detail(
    request,
    report,
    *,
    reject_form=None,
    assign_form=None,
):
    if reject_form is None:
        reject_form = RejectReportForm()
    if (
        report.status in (Report.Status.VERIFIED, Report.Status.ASSIGNED)
        and assign_form is None
    ):
        assign_form = AssignTechnicianForm()
    assignments = list(report.assignments.all())
    return render(
        request,
        "dashboard/report_detail.html",
        {
            "report": report,
            "reject_form": reject_form,
            "assign_form": assign_form,
            "assignments": assignments,
            "current_assignment": assignments[0] if assignments else None,
        },
    )


def _validation_error_message(exc):
    return " ".join(exc.messages) or "This action could not be completed."


def _form_error_message(form):
    errors = [
        str(error)
        for field_errors in form.errors.values()
        for error in field_errors
    ]
    return " ".join(errors) or "This action could not be completed."


@administrator_required
def report_detail(request, reference):
    """Render the administrator detail view for one report."""
    return _render_report_detail(request, _get_report(reference))


@administrator_required
@require_POST
def report_verify(request, reference):
    """Verify a reported fault report through the workflow service."""
    report = _get_report(reference)
    try:
        transition_report(report, Report.Status.VERIFIED, actor=request.user)
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
        return _render_report_detail(request, report)

    messages.success(request, f"Report {report.reference} verified.")
    return redirect("admin-report-detail", reference=report.reference)


@administrator_required
@require_POST
def report_reject(request, reference):
    """Reject a reported fault report with a required reason."""
    report = _get_report(reference)
    form = RejectReportForm(request.POST)
    if form.is_valid():
        try:
            transition_report(
                report,
                Report.Status.REJECTED,
                actor=request.user,
                rejection_reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            messages.error(request, _validation_error_message(exc))
        else:
            messages.success(request, f"Report {report.reference} rejected.")
            return redirect("admin-report-detail", reference=report.reference)
    elif report.status != Report.Status.REPORTED:
        messages.error(request, _form_error_message(form))

    return _render_report_detail(request, report, reject_form=form)


@administrator_required
@require_POST
def report_assign(request, reference):
    """Assign or reassign an active technician to a report."""
    report = _get_report(reference)
    form = AssignTechnicianForm(request.POST)
    if form.is_valid():
        try:
            assignment = assign_report(
                report,
                form.cleaned_data["technician"],
                assigned_by=request.user,
            )
        except ValidationError as exc:
            messages.error(request, _validation_error_message(exc))
        else:
            technician = assignment.technician
            display_name = technician.get_full_name() or technician.username
            messages.success(
                request,
                f"Report {report.reference} assigned to {display_name}.",
            )
            return redirect("admin-report-detail", reference=report.reference)
    elif report.status not in (
        Report.Status.VERIFIED,
        Report.Status.ASSIGNED,
    ):
        messages.error(request, _form_error_message(form))

    return _render_report_detail(request, report, assign_form=form)


@administrator_required
@require_POST
def report_close(request, reference):
    """Close a resolved fault report through the workflow service."""
    report = _get_report(reference)
    try:
        transition_report(report, Report.Status.CLOSED, actor=request.user)
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
        return _render_report_detail(request, report)

    messages.success(request, f"Report {report.reference} closed.")
    return redirect("admin-report-detail", reference=report.reference)


@administrator_required
def advisory_list(request):
    """Render all active and inactive advisories for administrators."""
    advisories = Advisory.objects.select_related(
        "ward",
        "created_by",
    ).order_by("-created_at", "-id")
    return render(
        request,
        "dashboard/advisory_list.html",
        {"advisories": advisories},
    )


@administrator_required
def advisory_create(request):
    """Create and publish a ward shortage advisory."""
    form = AdvisoryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            advisory = create_advisory(
                ward=form.cleaned_data["ward"],
                message=form.cleaned_data["message"],
                created_by=request.user,
            )
        except ValidationError as exc:
            messages.error(request, _validation_error_message(exc))
        else:
            messages.success(
                request,
                f"Advisory for {advisory.ward.name} published.",
            )
            return redirect("admin-advisory-list")

    return render(
        request,
        "dashboard/advisory_form.html",
        {"form": form, "advisory": None},
    )


@administrator_required
def advisory_edit(request, pk):
    """Edit an existing advisory without changing its creator."""
    advisory = get_object_or_404(
        Advisory.objects.select_related("ward", "created_by"),
        pk=pk,
    )
    form = AdvisoryForm(request.POST or None, instance=advisory)
    if request.method == "POST" and form.is_valid():
        try:
            advisory = update_advisory(
                advisory,
                ward=form.cleaned_data["ward"],
                message=form.cleaned_data["message"],
                actor=request.user,
            )
        except ValidationError as exc:
            messages.error(request, _validation_error_message(exc))
        else:
            messages.success(
                request,
                f"Advisory for {advisory.ward.name} updated.",
            )
            return redirect("admin-advisory-list")

    return render(
        request,
        "dashboard/advisory_form.html",
        {"form": form, "advisory": advisory},
    )


@administrator_required
@require_POST
def advisory_deactivate(request, pk):
    """Deactivate an advisory while retaining the record."""
    advisory = get_object_or_404(
        Advisory.objects.select_related("ward"),
        pk=pk,
    )
    try:
        set_advisory_active(
            advisory,
            is_active=False,
            actor=request.user,
        )
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
    else:
        messages.success(
            request,
            f"Advisory for {advisory.ward.name} deactivated.",
        )
    return redirect("admin-advisory-list")


@administrator_required
@require_POST
def advisory_reactivate(request, pk):
    """Reactivate an advisory so it can appear in public notices."""
    advisory = get_object_or_404(
        Advisory.objects.select_related("ward"),
        pk=pk,
    )
    try:
        set_advisory_active(
            advisory,
            is_active=True,
            actor=request.user,
        )
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
    else:
        messages.success(
            request,
            f"Advisory for {advisory.ward.name} reactivated.",
        )
    return redirect("admin-advisory-list")


@administrator_required
def waterpoint_list(request):
    """Render all active and inactive water points for administrators."""
    water_points = WaterPoint.objects.select_related("ward").order_by(
        "name",
        "id",
    )
    return render(
        request,
        "dashboard/waterpoint_list.html",
        {"water_points": water_points},
    )


@administrator_required
def waterpoint_create(request):
    """Create a new water point through the water point service."""
    form = WaterPointForm(
        request.POST or None,
        request.FILES or None,
    )
    if request.method == "POST" and form.is_valid():
        try:
            water_point = create_water_point(
                name=form.cleaned_data["name"],
                ward=form.cleaned_data["ward"],
                latitude=form.cleaned_data["latitude"],
                longitude=form.cleaned_data["longitude"],
                is_active=form.cleaned_data["is_active"],
                photo=form.cleaned_data["photo"],
                actor=request.user,
            )
        except ValidationError as exc:
            messages.error(request, _validation_error_message(exc))
        else:
            messages.success(
                request,
                f"Water point {water_point.name} added.",
            )
            return redirect("admin-waterpoint-list")

    return render(
        request,
        "dashboard/waterpoint_form.html",
        {"form": form, "water_point": None},
    )


@administrator_required
def waterpoint_edit(request, pk):
    """Edit water point details without changing derived operational status."""
    water_point = get_object_or_404(
        WaterPoint.objects.select_related("ward"),
        pk=pk,
    )
    form = WaterPointForm(
        request.POST or None,
        request.FILES or None,
        instance=water_point,
    )
    if request.method == "POST" and form.is_valid():
        photo = (
            form.cleaned_data["photo"]
            if "photo" in form.changed_data
            else PHOTO_UNCHANGED
        )
        try:
            water_point = update_water_point(
                water_point,
                name=form.cleaned_data["name"],
                ward=form.cleaned_data["ward"],
                latitude=form.cleaned_data["latitude"],
                longitude=form.cleaned_data["longitude"],
                is_active=form.cleaned_data["is_active"],
                photo=photo,
                actor=request.user,
            )
        except ValidationError as exc:
            messages.error(request, _validation_error_message(exc))
        else:
            messages.success(
                request,
                f"Water point {water_point.name} updated.",
            )
            return redirect("admin-waterpoint-list")

    return render(
        request,
        "dashboard/waterpoint_form.html",
        {"form": form, "water_point": water_point},
    )


@administrator_required
@require_POST
def waterpoint_deactivate(request, pk):
    """Deactivate a water point while retaining its linked data."""
    water_point = get_object_or_404(
        WaterPoint.objects.select_related("ward"),
        pk=pk,
    )
    try:
        set_water_point_active(
            water_point,
            is_active=False,
            actor=request.user,
        )
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
    else:
        messages.success(
            request,
            f"Water point {water_point.name} deactivated.",
        )
    return redirect("admin-waterpoint-list")


@administrator_required
@require_POST
def waterpoint_reactivate(request, pk):
    """Reactivate a water point so it returns to public surfaces."""
    water_point = get_object_or_404(
        WaterPoint.objects.select_related("ward"),
        pk=pk,
    )
    try:
        set_water_point_active(
            water_point,
            is_active=True,
            actor=request.user,
        )
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
    else:
        messages.success(
            request,
            f"Water point {water_point.name} reactivated.",
        )
    return redirect("admin-waterpoint-list")


def _get_current_job(reference, technician):
    latest_assignment = Assignment.objects.filter(
        report=OuterRef("pk"),
    ).order_by("-assigned_at", "-id")
    return get_object_or_404(
        Report.objects.select_related(
            "water_point",
            "water_point__ward",
        )
        .annotate(
            current_technician_id=Subquery(
                latest_assignment.values("technician_id")[:1]
            ),
            current_assigned_at=Subquery(
                latest_assignment.values("assigned_at")[:1]
            ),
        )
        .filter(
            reference=reference,
            status__in=CURRENT_JOB_STATUSES,
            current_technician_id=technician.pk,
        )
    )


def _render_job_detail(request, report, *, resolve_form=None):
    if (
        report.status == Report.Status.IN_PROGRESS
        and resolve_form is None
    ):
        resolve_form = RepairNoteForm()
    return render(
        request,
        "dashboard/job_detail.html",
        {
            "report": report,
            "resolve_form": resolve_form,
        },
    )


@technician_required
def job_detail(request, reference):
    """Render one current job for its assigned technician."""
    return _render_job_detail(
        request,
        _get_current_job(reference, request.user),
    )


@technician_required
@require_POST
def job_start(request, reference):
    """Move an assigned job to in progress through the workflow service."""
    report = _get_current_job(reference, request.user)
    try:
        transition_report(
            report,
            Report.Status.IN_PROGRESS,
            actor=request.user,
        )
    except ValidationError as exc:
        messages.error(request, _validation_error_message(exc))
        return _render_job_detail(request, report)

    messages.success(request, f"Job {report.reference} started.")
    return redirect("technician-job-detail", reference=report.reference)


@technician_required
@require_POST
def job_resolve(request, reference):
    """Resolve an in-progress job with a required repair note."""
    report = _get_current_job(reference, request.user)
    form = RepairNoteForm(request.POST)
    if form.is_valid():
        try:
            transition_report(
                report,
                Report.Status.RESOLVED,
                actor=request.user,
                note=form.cleaned_data["note"],
            )
        except ValidationError as exc:
            messages.error(request, _validation_error_message(exc))
        else:
            messages.success(request, f"Job {report.reference} resolved.")
            return redirect("technician-jobs")
    elif report.status != Report.Status.IN_PROGRESS:
        messages.error(request, _form_error_message(form))

    return _render_job_detail(request, report, resolve_form=form)


@technician_required
def my_jobs(request):
    """Render the signed-in technician's current assigned and in-progress jobs."""
    latest_assignment = Assignment.objects.filter(
        report=OuterRef("pk"),
    ).order_by("-assigned_at", "-id")

    jobs = (
        Report.objects.select_related("water_point", "water_point__ward")
        .annotate(
            current_technician_id=Subquery(
                latest_assignment.values("technician_id")[:1]
            ),
            current_assigned_at=Subquery(
                latest_assignment.values("assigned_at")[:1]
            ),
        )
        .filter(
            status__in=CURRENT_JOB_STATUSES,
            current_technician_id=request.user.pk,
        )
        .order_by("-current_assigned_at", "-id")
    )

    page_obj = Paginator(jobs, JOBS_PER_PAGE).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "dashboard/my_jobs.html",
        {"page_obj": page_obj},
    )
