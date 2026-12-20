(function () {
    "use strict";

    const STATUS_LABELS = {
        reported: "Reported",
        verified: "Verified",
        assigned: "Assigned",
        in_progress: "In progress",
        resolved: "Resolved",
        closed: "Closed",
        rejected: "Rejected",
    };
    const CATEGORY_LABELS = {
        no_water: "No water",
        broken_pump: "Broken pump",
        contaminated: "Contaminated",
        other: "Other",
    };
    const DEFAULT_ERROR =
        "No matching report was found. Check the reference and phone number and try again.";
    const NETWORK_ERROR =
        "Could not check the report status. Check your connection and try again.";
    const RATE_LIMIT_ERROR =
        "Too many tracking attempts. Please wait a minute and try again.";

    const form = document.getElementById("track-form");
    if (!form) {
        return;
    }

    const submitButton = document.getElementById("track-submit");
    const statusElement = document.getElementById("track-form-status");
    const retryButton = document.getElementById("track-retry");
    const resultSection = document.getElementById("track-result");
    const resultHeading = document.getElementById("track-result-heading");
    const resultStatus = document.getElementById("track-result-status");
    const resultReference = document.getElementById("track-result-reference");
    const resultWaterPoint = document.getElementById(
        "track-result-water-point"
    );
    const resultCategory = document.getElementById("track-result-category");
    const resultCreated = document.getElementById("track-result-created");
    const resultUpdated = document.getElementById("track-result-updated");
    const historyElement = document.getElementById("track-history");
    const defaultSubmitLabel = submitButton
        ? submitButton.textContent.trim()
        : "Track report";
    let isSubmitting = false;

    function setStatus(message, type, showRetry) {
        if (!statusElement) {
            return;
        }
        statusElement.textContent = message;
        statusElement.classList.remove(
            "report-status--error",
            "report-status--success"
        );
        if (type === "error") {
            statusElement.classList.add("report-status--error");
        } else if (type === "success") {
            statusElement.classList.add("report-status--success");
        }
        if (retryButton) {
            retryButton.hidden = !showRetry;
        }
    }

    function setLoading(isLoading) {
        if (submitButton) {
            submitButton.disabled = isLoading;
            submitButton.textContent = isLoading
                ? "Checking status…"
                : defaultSubmitLabel;
        }
        form.setAttribute("aria-busy", isLoading ? "true" : "false");
    }

    function resetResult() {
        if (resultSection) {
            resultSection.hidden = true;
        }
        if (historyElement) {
            historyElement.textContent = "";
        }
    }

    function statusLabel(status) {
        if (
            typeof status === "string" &&
            Object.prototype.hasOwnProperty.call(STATUS_LABELS, status)
        ) {
            return STATUS_LABELS[status];
        }
        return "Unknown";
    }

    function statusClass(status) {
        if (
            typeof status === "string" &&
            Object.prototype.hasOwnProperty.call(STATUS_LABELS, status)
        ) {
            return status;
        }
        return "unknown";
    }

    function categoryLabel(category) {
        if (
            typeof category === "string" &&
            Object.prototype.hasOwnProperty.call(CATEGORY_LABELS, category)
        ) {
            return CATEGORY_LABELS[category];
        }
        return "Unknown";
    }

    function formatDateTime(value) {
        const date = new Date(value);
        if (Number.isNaN(date.getTime())) {
            return "Not available";
        }
        return date.toLocaleString(undefined, {
            dateStyle: "medium",
            timeStyle: "short",
        });
    }

    function textOrFallback(value, fallback) {
        if (typeof value === "string" && value.trim() !== "") {
            return value;
        }
        return fallback;
    }

    function renderHistory(updates) {
        if (!historyElement) {
            return;
        }
        historyElement.textContent = "";

        if (!Array.isArray(updates) || updates.length === 0) {
            const emptyItem = document.createElement("li");
            emptyItem.className = "track-history__item";
            emptyItem.textContent = "No status updates are available yet.";
            historyElement.appendChild(emptyItem);
            return;
        }

        updates.forEach(function (update) {
            const item = document.createElement("li");
            item.className = "track-history__item";

            const transition = document.createElement("p");
            transition.className = "track-history__transition";
            if (update && update.from_status) {
                transition.textContent =
                    statusLabel(update.from_status) +
                    " → " +
                    statusLabel(update.to_status);
            } else {
                transition.textContent =
                    "Report received: " +
                    statusLabel(update && update.to_status);
            }
            item.appendChild(transition);

            const time = document.createElement("time");
            time.className = "track-history__time";
            if (update && typeof update.created_at === "string") {
                time.dateTime = update.created_at;
            }
            time.textContent = formatDateTime(update && update.created_at);
            item.appendChild(time);

            historyElement.appendChild(item);
        });
    }

    function renderReport(data) {
        if (
            !data ||
            typeof data !== "object" ||
            typeof data.reference !== "string" ||
            !resultSection
        ) {
            return false;
        }

        if (resultStatus) {
            resultStatus.textContent = statusLabel(data.status);
            resultStatus.className =
                "track-status-badge track-status-badge--" +
                statusClass(data.status);
        }
        if (resultReference) {
            resultReference.textContent = data.reference;
        }

        const waterPoint =
            data.water_point && typeof data.water_point === "object"
                ? data.water_point.name
                : "";
        if (resultWaterPoint) {
            resultWaterPoint.textContent = textOrFallback(
                waterPoint,
                "Unavailable"
            );
        }
        if (resultCategory) {
            resultCategory.textContent = categoryLabel(data.category);
        }
        if (resultCreated) {
            resultCreated.textContent = formatDateTime(data.created_at);
        }
        if (resultUpdated) {
            resultUpdated.textContent = formatDateTime(data.updated_at);
        }

        renderHistory(data.updates);
        resultSection.hidden = false;
        if (resultHeading) {
            resultHeading.focus();
        }
        return true;
    }

    async function trackReport() {
        if (isSubmitting) {
            return;
        }
        if (!form.reportValidity()) {
            return;
        }

        isSubmitting = true;
        resetResult();
        setLoading(true);
        setStatus("Checking report status…", "", false);

        const referenceInput = form.querySelector('input[name="reference"]');
        const phoneInput = form.querySelector(
            'input[name="reporter_phone"]'
        );
        const payload = {
            reference: referenceInput ? referenceInput.value.trim() : "",
            reporter_phone: phoneInput ? phoneInput.value.trim() : "",
        };

        try {
            const response = await fetch(
                form.dataset.apiUrl || "/api/reports/track/",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        Accept: "application/json",
                    },
                    body: JSON.stringify(payload),
                }
            );

            let data = null;
            try {
                data = await response.json();
            } catch (error) {
                data = null;
            }

            if (response.status === 200) {
                if (!renderReport(data)) {
                    throw new Error("Unexpected tracking response");
                }
                setStatus("Report details loaded.", "success", false);
                return;
            }

            if (response.status === 429) {
                setStatus(RATE_LIMIT_ERROR, "error", false);
                return;
            }

            if (response.status === 400) {
                const message =
                    data && typeof data.detail === "string"
                        ? data.detail
                        : DEFAULT_ERROR;
                setStatus(message, "error", false);
                return;
            }

            throw new Error("Tracking request failed: " + response.status);
        } catch (error) {
            console.error(error);
            setStatus(NETWORK_ERROR, "error", true);
        } finally {
            isSubmitting = false;
            setLoading(false);
        }
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        trackReport();
    });

    if (retryButton) {
        retryButton.addEventListener("click", trackReport);
    }
})();
