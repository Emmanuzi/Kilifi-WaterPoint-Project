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
    const nearMeButton = document.getElementById("near-me-button");
    const nearbyPanel = document.getElementById("nearby-panel");
    const nearbyStatus = document.getElementById("nearby-status");
    const nearbyResults = document.getElementById("nearby-results");
    const nearbyRetry = document.getElementById("nearby-retry");
    const requestedWaterPointId = Number(
        new URLSearchParams(window.location.search).get("water_point")
    );
    let userMarker = null;
    let lastPosition = null;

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

    function setNearbyStatus(message, type, showRetry) {
        if (!nearbyStatus) {
            return;
        }
        nearbyStatus.textContent = message;
        nearbyStatus.classList.remove("map-status--error", "map-status--success");
        if (type === "error") {
            nearbyStatus.classList.add("map-status--error");
        } else if (type === "success") {
            nearbyStatus.classList.add("map-status--success");
        }
        if (nearbyRetry) {
            nearbyRetry.hidden = !showRetry;
        }
    }

    function formatDistance(distanceMetres) {
        const distance = Number(distanceMetres);
        if (!Number.isFinite(distance) || distance < 0) {
            return "Distance unavailable";
        }
        if (distance < 1000) {
            return Math.round(distance) + " m";
        }
        return (distance / 1000).toFixed(1) + " km";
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

    function createUserMarkerIcon() {
        return L.divIcon({
            className: "user-marker",
            html: '<span class="user-marker__dot" aria-hidden="true"></span>',
            iconSize: [20, 20],
            iconAnchor: [10, 10],
            popupAnchor: [0, -12],
        });
    }

    function showUserLocation(latitude, longitude) {
        const latLng = [latitude, longitude];
        if (!userMarker) {
            userMarker = L.marker(latLng, {
                icon: createUserMarkerIcon(),
                title: "Your location",
                alt: "Your location",
                zIndexOffset: 1000,
            })
                .bindPopup("Your location")
                .addTo(map);
        } else {
            userMarker.setLatLng(latLng);
        }
        return userMarker;
    }

    function renderNearbyResults(waterPoints) {
        if (!nearbyResults) {
            return;
        }
        nearbyResults.textContent = "";
        waterPoints.forEach(function (waterPoint) {
            const item = document.createElement("li");
            item.className = "nearby-result";

            const link = document.createElement("a");
            link.className = "nearby-result__name";
            link.href = detailUrl(waterPoint.id);
            link.textContent = waterPoint.name || "Unnamed water point";
            item.appendChild(link);

            const meta = document.createElement("p");
            meta.className = "nearby-result__meta";
            const statusLabel =
                STATUS_LABELS[waterPoint.status] || "Unknown";
            const parts = [];
            if (waterPoint.ward) {
                parts.push(waterPoint.ward);
            }
            parts.push(statusLabel);
            parts.push(formatDistance(waterPoint.distance_m));
            meta.textContent = parts.join(" · ");
            item.appendChild(meta);

            nearbyResults.appendChild(item);
        });
        nearbyResults.hidden = waterPoints.length === 0;
    }

    async function fetchNearby(latitude, longitude) {
        if (!nearbyPanel) {
            return;
        }
        nearbyPanel.hidden = false;
        if (nearbyResults) {
            nearbyResults.textContent = "";
            nearbyResults.hidden = true;
        }
        setNearbyStatus("Finding nearest water points…");

        try {
            const url = new URL(
                mapElement.dataset.nearbyUrl || "",
                window.location.origin
            );
            url.searchParams.set("latitude", String(latitude));
            url.searchParams.set("longitude", String(longitude));

            const response = await fetch(url.toString(), {
                headers: { Accept: "application/json" },
            });
            if (!response.ok) {
                throw new Error("Nearby request failed: " + response.status);
            }

            const waterPoints = await response.json();
            if (!Array.isArray(waterPoints)) {
                throw new Error("Unexpected nearby response");
            }

            if (waterPoints.length === 0) {
                setNearbyStatus(
                    "No active water points are available near you yet."
                );
                return;
            }

            renderNearbyResults(waterPoints);
            setNearbyStatus(
                waterPoints.length +
                    " nearest active water point" +
                    (waterPoints.length === 1 ? "" : "s") +
                    " shown.",
                "success"
            );

            const bounds = [[latitude, longitude]];
            waterPoints.forEach(function (waterPoint) {
                const pointLatitude = Number(waterPoint.latitude);
                const pointLongitude = Number(waterPoint.longitude);
                if (
                    Number.isFinite(pointLatitude) &&
                    Number.isFinite(pointLongitude)
                ) {
                    bounds.push([pointLatitude, pointLongitude]);
                }
            });
            if (bounds.length > 1) {
                map.fitBounds(bounds, { padding: [32, 32], maxZoom: 16 });
            } else {
                map.setView([latitude, longitude], 15);
            }
        } catch (error) {
            console.error(error);
            setNearbyStatus(
                "Could not load nearby water points. Please try again.",
                "error",
                true
            );
        }
    }

    function requestNearby() {
        if (!nearbyPanel) {
            return;
        }
        nearbyPanel.hidden = false;
        if (nearbyResults) {
            nearbyResults.textContent = "";
            nearbyResults.hidden = true;
        }

        if (!navigator.geolocation) {
            setNearbyStatus(
                "Location is not supported by this browser. You can still explore the map.",
                "error"
            );
            return;
        }

        setNearbyStatus("Finding your location…");
        navigator.geolocation.getCurrentPosition(
            function (position) {
                const latitude = Number(position.coords.latitude);
                const longitude = Number(position.coords.longitude);
                if (
                    !Number.isFinite(latitude) ||
                    !Number.isFinite(longitude) ||
                    latitude < -90 ||
                    latitude > 90 ||
                    longitude < -180 ||
                    longitude > 180
                ) {
                    setNearbyStatus(
                        "Your location could not be determined. Please try again.",
                        "error"
                    );
                    return;
                }
                lastPosition = { latitude: latitude, longitude: longitude };
                showUserLocation(latitude, longitude);
                fetchNearby(latitude, longitude);
            },
            function (error) {
                let message =
                    "Your location is currently unavailable. Please try again.";
                if (error && error.code === 1) {
                    message =
                        "Location access was denied. Allow location access in your browser settings to use Near me.";
                } else if (error && error.code === 3) {
                    message =
                        "Finding your location timed out. Please try again.";
                }
                setNearbyStatus(message, "error");
            },
            {
                enableHighAccuracy: true,
                timeout: 10000,
                maximumAge: 60000,
            }
        );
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

    if (nearbyRetry) {
        nearbyRetry.addEventListener("click", function () {
            if (!window.L || !lastPosition) {
                requestNearby();
                return;
            }
            fetchNearby(lastPosition.latitude, lastPosition.longitude);
        });
    }

    if (!window.L) {
        if (nearMeButton) {
            nearMeButton.disabled = true;
        }
        setStatus(
            "Could not load the map library. Check your connection and try again.",
            "error",
            true
        );
        return;
    }

    const map = L.map(mapElement).setView(DEFAULT_CENTER, DEFAULT_ZOOM);
    const markerLayer = L.layerGroup().addTo(map);

    if (nearMeButton) {
        nearMeButton.addEventListener("click", requestNearby);
    }

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        // OSM's tile usage policy requires a Referer identifying this site.
        referrerPolicy: "strict-origin-when-cross-origin",
        attribution:
            '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);

    loadWaterPoints();
})();
