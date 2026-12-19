(function () {
    "use strict";

    const form = document.getElementById("report-form");
    if (!form) {
        return;
    }

    const submitButton = document.getElementById("report-submit");
    const statusElement = document.getElementById("report-form-status");
    const retryButton = document.getElementById("report-retry");
    const errorElements = form.querySelectorAll("[data-error-for]");
    const defaultSubmitLabel = submitButton
        ? submitButton.textContent.trim()
        : "Submit report";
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
                ? "Submitting report…"
                : defaultSubmitLabel;
        }
        form.setAttribute("aria-busy", isLoading ? "true" : "false");
    }

    function clearFieldErrors() {
        errorElements.forEach(function (errorElement) {
            errorElement.textContent = "";
            errorElement.hidden = true;
        });
    }

    function showFieldError(field, message) {
        const errorElement = form.querySelector(
            '[data-error-for="' + field + '"]'
        );
        if (!errorElement) {
            return false;
        }
        errorElement.textContent = message;
        errorElement.hidden = false;
        return true;
    }

    function errorMessageFor(value) {
        if (Array.isArray(value)) {
            return value.join(" ");
        }
        if (value && typeof value === "object") {
            return Object.values(value).map(errorMessageFor).join(" ");
        }
        return String(value);
    }

    function showApiErrors(errors) {
        const generalMessages = [];
        let hasFieldError = false;

        Object.entries(errors || {}).forEach(function (entry) {
            const field = entry[0];
            const message = errorMessageFor(entry[1]);
            if (showFieldError(field, message)) {
                hasFieldError = true;
            } else {
                generalMessages.push(message);
            }
        });

        if (generalMessages.length > 0) {
            setStatus(generalMessages.join(" "), "error", false);
        } else if (hasFieldError) {
            setStatus(
                "Please fix the highlighted fields and try again.",
                "error",
                false
            );
        } else {
            setStatus(
                "Could not submit your report. Please try again.",
                "error",
                true
            );
        }
    }

    function buildConfirmationUrl(reference) {
        const base =
            form.dataset.confirmationUrlBase || "/reports/submitted/";
        return (
            base.replace(/\/?$/, "/") + encodeURIComponent(reference) + "/"
        );
    }

    async function submitReport() {
        if (isSubmitting) {
            return;
        }
        if (!form.reportValidity()) {
            return;
        }

        isSubmitting = true;
        clearFieldErrors();
        setLoading(true);
        setStatus("Submitting your report…", "", false);

        try {
            const formData = new FormData(form);
            const photoInput = form.querySelector('input[name="photo"]');
            if (
                photoInput &&
                (!photoInput.files || photoInput.files.length === 0)
            ) {
                formData.delete("photo");
            }

            const response = await fetch(
                form.dataset.apiUrl || "/api/reports/",
                {
                    method: "POST",
                    body: formData,
                    headers: { Accept: "application/json" },
                }
            );

            let data = null;
            try {
                data = await response.json();
            } catch (error) {
                data = null;
            }

            if (response.status === 201) {
                if (!data || !data.reference) {
                    throw new Error("Missing report reference");
                }
                setStatus(
                    "Report submitted. Redirecting to confirmation…",
                    "success",
                    false
                );
                window.location.assign(buildConfirmationUrl(data.reference));
                return;
            }

            if (response.status === 400 && data && typeof data === "object") {
                showApiErrors(data);
                return;
            }

            throw new Error("Report submission failed: " + response.status);
        } catch (error) {
            console.error(error);
            setStatus(
                "Could not submit your report. Check your connection and try again.",
                "error",
                true
            );
        } finally {
            isSubmitting = false;
            setLoading(false);
        }
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        submitReport();
    });

    if (retryButton) {
        retryButton.addEventListener("click", submitReport);
    }

    form.addEventListener("input", function (event) {
        const field = event.target && event.target.name;
        if (!field) {
            return;
        }
        const errorElement = form.querySelector(
            '[data-error-for="' + field + '"]'
        );
        if (errorElement) {
            errorElement.textContent = "";
            errorElement.hidden = true;
        }
    });
})();
