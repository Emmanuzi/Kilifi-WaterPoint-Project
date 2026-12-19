(function () {
    "use strict";

    const STATUS_LABELS = {
        working: "Working",
        faulty: "Faulty",
    };
    const DEFAULT_CENTER = [-3.61, 39.84];
    const DEFAULT_ZOOM = 13;
    const FALLBACK_STATUS = "unknown";

    const mapElement = document.getElementById("map");
    const statusElement = document.getElementById("map-status");
    const retryButton = document.getElementById("map-retry");
    const requestedWaterPointId = Number(
        new URLSearchParams(window.location.search).get("water_point")
    );

    function setStatus(message, type, showRetry) {
        if (!statusElement) {
            return;
        }
        statusElement.textContent = message;
        statusElement.classList.remove("map-status--error", "map-status--success");
        if (type === "error") {
            statusElement.classList.add("map-status--error");
        } else if (type === "success") {
            statusElement.classList.add("map-status--success");
        }
        if (retryButton) {
            retryButton.hidden = !showRetry;
        }
    }

    function detailUrl(id) {
        const template = mapElement.dataset.detailUrlTemplate || "";
        return template.replace(/0\/$/, encodeURIComponent(String(id)) + "/");
    }

    function createMarkerIcon(status) {
        const knownStatus = Object.prototype.hasOwnProperty.call(
            STATUS_LABELS,
            status
        )
            ? status
            : FALLBACK_STATUS;
        const symbol = knownStatus === "working" ? "W" : knownStatus === "faulty" ? "!" : "?";

        return L.divIcon({
            className: "wp-marker wp-marker--" + knownStatus,
            html:
                '<span class="wp-marker__symbol" aria-hidden="true">' +
                symbol +
                "</span>",
            iconSize: [30, 30],
            iconAnchor: [15, 15],
            popupAnchor: [0, -16],
        });
    }

    function createPopupContent(waterPoint) {
        const container = document.createElement("div");
        container.className = "wp-popup";

        const name = document.createElement("strong");
        name.className = "wp-popup__name";
        name.textContent = waterPoint.name || "Unnamed water point";
        container.appendChild(name);

        const ward = document.createElement("div");
        ward.className = "wp-popup__ward";
        ward.textContent = waterPoint.ward || "";
        container.appendChild(ward);

        const status = document.createElement("div");
        status.className = "wp-popup__status";
        status.textContent =
            "Status: " + (STATUS_LABELS[waterPoint.status] || "Unknown");
        container.appendChild(status);

        const detailLink = document.createElement("a");
        detailLink.className = "wp-popup__link";
        detailLink.textContent = "View details";
        detailLink.href = detailUrl(waterPoint.id);
        container.appendChild(detailLink);

        return container;
    }

    async function loadWaterPoints() {
        setStatus("Loading water points…");
        markerLayer.clearLayers();

        try {
            const response = await fetch(mapElement.dataset.waterpointsUrl, {
                headers: { Accept: "application/json" },
            });
            if (!response.ok) {
                throw new Error("Water point request failed: " + response.status);
            }

            const waterPoints = await response.json();
            if (!Array.isArray(waterPoints)) {
                throw new Error("Unexpected water point response");
            }

            if (waterPoints.length === 0) {
                setStatus("No active water points to display yet.");
                return;
            }

            const bounds = [];
            let focusMarker = null;

            waterPoints.forEach(function (waterPoint) {
                const latitude = Number(waterPoint.latitude);
                const longitude = Number(waterPoint.longitude);
                if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
                    return;
                }

                const statusLabel =
                    STATUS_LABELS[waterPoint.status] || "Unknown";
                const marker = L.marker([latitude, longitude], {
                    icon: createMarkerIcon(waterPoint.status),
                    title: waterPoint.name + " — " + statusLabel,
                    alt: waterPoint.name + ", " + statusLabel,
                });
                marker.bindPopup(createPopupContent(waterPoint));
                markerLayer.addLayer(marker);
                bounds.push([latitude, longitude]);

                if (Number(waterPoint.id) === requestedWaterPointId) {
                    focusMarker = marker;
                }
            });

            if (focusMarker) {
                map.setView(focusMarker.getLatLng(), 16);
                focusMarker.openPopup();
                setStatus("Showing the selected water point.", "success");
            } else if (bounds.length > 0) {
                map.fitBounds(bounds, { padding: [24, 24], maxZoom: 16 });
                setStatus(
                    bounds.length +
                        " active water point" +
                        (bounds.length === 1 ? "" : "s") +
                        " shown.",
                    "success"
                );
            } else {
                setStatus("No active water points to display yet.");
            }
        } catch (error) {
            console.error(error);
            setStatus(
                "Could not load water points. Please try again.",
                "error",
                true
            );
        }
    }

    if (!mapElement) {
        return;
    }

    if (retryButton) {
        retryButton.addEventListener("click", function () {
            if (!window.L) {
                window.location.reload();
                return;
            }
            loadWaterPoints();
        });
    }

    if (!window.L) {
        setStatus(
            "Could not load the map library. Check your connection and try again.",
            "error",
            true
        );
        return;
    }

    const map = L.map(mapElement).setView(DEFAULT_CENTER, DEFAULT_ZOOM);
    const markerLayer = L.layerGroup().addTo(map);

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        // OSM's tile usage policy requires a Referer identifying this site.
        referrerPolicy: "strict-origin-when-cross-origin",
        attribution:
            '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);

    loadWaterPoints();
})();
