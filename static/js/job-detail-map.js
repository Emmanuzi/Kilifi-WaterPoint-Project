(function () {
    "use strict";

    const mapElement = document.getElementById("job-map");
    if (!mapElement) {
        return;
    }

    const latitude = Number(mapElement.dataset.latitude);
    const longitude = Number(mapElement.dataset.longitude);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
        mapElement.textContent = "Job location coordinates are unavailable.";
        return;
    }

    if (!window.L) {
        mapElement.textContent =
            "The interactive map could not load. Coordinates: " +
            latitude +
            ", " +
            longitude;
        return;
    }

    const map = L.map(mapElement).setView([latitude, longitude], 16);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        // OSM's tile usage policy requires a Referer identifying this site.
        referrerPolicy: "strict-origin-when-cross-origin",
        attribution:
            '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);

    const marker = L.marker([latitude, longitude]).addTo(map);

    const popup = document.createElement("div");
    popup.className = "job-map__popup";

    const name = document.createElement("strong");
    name.className = "job-map__popup-name";
    name.textContent = mapElement.dataset.label || "Water point";
    popup.appendChild(name);

    const status = document.createElement("div");
    status.className = "job-map__popup-status";
    status.textContent =
        "Status: " + (mapElement.dataset.status || "Unknown");
    popup.appendChild(status);

    marker.bindPopup(popup);
    marker.openPopup();
})();
