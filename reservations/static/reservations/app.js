(() => {
  const mapElement = document.getElementById("parking-map");
  const locationsElement = document.getElementById("map-locations");
  const mapFallbackElement = document.getElementById("map-fallback");
  const mapFallbackMessage = document.getElementById("map-fallback-message");
  const locationButton = document.getElementById("use-location");
  const availabilityStatus = document.getElementById("availability-status");
  const spaceMarkers = new Map();
  let map;
  const showMapFallback = (message) => {
    if (!mapFallbackElement) return;
    if (mapFallbackMessage) mapFallbackMessage.textContent = message;
    mapFallbackElement.hidden = false;
  };
  const hideMapFallback = () => {
    if (mapFallbackElement) mapFallbackElement.hidden = true;
  };

  if (mapElement && locationsElement && window.L) {
    const locations = JSON.parse(locationsElement.textContent);
    const center = JSON.parse(document.getElementById("map-center").textContent);
    const searchParams = new URLSearchParams(window.location.search);
    map = L.map(mapElement, { scrollWheelZoom: false }).setView(
      [center.latitude, center.longitude],
      center.zoom,
    );
    let tileErrors = 0;
    const tileLayer = L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
      {
        maxZoom: 19,
        subdomains: "abcd",
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
      },
    );
    tileLayer.on("tileload", () => {
      if (tileErrors === 0) hideMapFallback();
    });
    tileLayer.on("tileerror", () => {
      tileErrors += 1;
      if (tileErrors >= 2) {
        showMapFallback(
          "Map tiles could not be loaded. Search results below are still available.",
        );
      }
    });
    tileLayer.addTo(map);

    const markers = [];
    locations.forEach((location) => {
      const marker = L.marker([location.latitude, location.longitude], {
        icon: L.divIcon({
          className: "",
          html: location.kind === "gas"
            ? '<span class="map-marker gas-marker"><span>G</span></span>'
            : '<span class="map-marker"><span>P</span></span>',
          iconSize: [32, 38],
          iconAnchor: [16, 34],
        }),
      }).addTo(map);
      const popup = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = location.name;
      popup.append(title);
      const detail = document.createElement("p");
      detail.textContent = location.kind === "gas"
        ? "Gas station · sample data"
        : `${location.school_name ? `${location.school_name} · ` : ""}${location.space_number ? `Space ${location.space_number} · ` : ""}$${location.price}/hour · ${location.available ? "Available" : "Unavailable"} · ${location.is_sample ? "Sample data" : "Location listing"}`;
      popup.append(detail);
      if (location.space_id && location.available && location.can_reserve) {
        const reserve = document.createElement("a");
        reserve.href = `/parking/reserve/?space=${encodeURIComponent(location.space_id)}`;
        reserve.textContent = "Reserve this space";
        popup.append(reserve);
      }
      marker.bindPopup(popup);
      if (location.space_id) {
        spaceMarkers.set(String(location.space_id), { marker, detail, location });
      }
      markers.push(marker);
    });

    const userLatitude = Number(searchParams.get("lat"));
    const userLongitude = Number(searchParams.get("lng"));
    if (
      Number.isFinite(userLatitude) &&
      Number.isFinite(userLongitude) &&
      userLatitude >= -90 &&
      userLatitude <= 90 &&
      userLongitude >= -180 &&
      userLongitude <= 180 &&
      searchParams.has("lat") &&
      searchParams.has("lng")
    ) {
      L.circleMarker(
        [userLatitude, userLongitude],
        {
          radius: 8,
          color: "#1769d2",
          fillColor: "#1769d2",
          fillOpacity: 0.8,
        },
      ).addTo(map).bindPopup("Your current location");
    }

    const hasLocationSearch = searchParams.has("location") || searchParams.has("lat");
    if (!hasLocationSearch && markers.length > 1) {
      map.fitBounds(L.featureGroup(markers).getBounds().pad(0.18), { maxZoom: 15 });
    } else if (!hasLocationSearch && markers.length === 1) {
      map.setView(markers[0].getLatLng(), 15);
    }

  } else if (mapElement) {
    showMapFallback(
      "The interactive map is unavailable. Use the searchable parking and gas listings below.",
    );
  }

  if (locationButton) {
    locationButton.addEventListener("click", () => {
      if (!navigator.geolocation) {
        locationButton.textContent = "Location is not available in this browser";
        return;
      }
      locationButton.disabled = true;
      locationButton.textContent = "Finding your location…";
      navigator.geolocation.getCurrentPosition(
        (position) => {
          const params = new URLSearchParams(window.location.search);
          params.delete("location");
          params.set("lat", position.coords.latitude);
          params.set("lng", position.coords.longitude);
          window.location.assign(`${window.location.pathname}?${params.toString()}#results-title`);
        },
        () => {
          locationButton.textContent = "Location permission unavailable";
          locationButton.disabled = false;
        },
        { enableHighAccuracy: false, timeout: 10000 },
      );
    });
  }

  const refreshAvailability = async () => {
    if (!availabilityStatus) return;
    const url = new URL(availabilityStatus.dataset.availabilityUrl, window.location.origin);
    if (availabilityStatus.dataset.arrival && availabilityStatus.dataset.departure) {
      url.searchParams.set("arrival", availabilityStatus.dataset.arrival);
      url.searchParams.set("departure", availabilityStatus.dataset.departure);
    }

    try {
      const response = await fetch(url, {
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error(`Availability request failed (${response.status}).`);
      const payload = await response.json();
      payload.spaces.forEach((space) => {
        const card = document.querySelector(`[data-space-id="${space.id}"]`);
        if (card) {
          card.dataset.available = String(space.available);
          card.dataset.canReserve = String(space.can_reserve);
          card.dataset.spaceAuthorized = String(space.space_authorized);
          const label = card.querySelector(".spot-availability");
          const count = card.querySelector(".spot-count");
          if (label) {
            label.textContent = space.is_booked
              ? "Booked"
              : !space.school_approved
                ? "School approval pending"
                : !space.space_authorized
                  ? "Authorized schedule pending"
                  : space.available ? "Available" : "Unavailable";
          }
          if (count) count.textContent = space.available ? "1 space" : "Unavailable";
          const action = card.querySelector(".spot-reserve-action");
          if (action) {
            action.replaceChildren();
            const link = document.createElement("a");
            link.className = "spot-reserve-link";
            link.href = space.requires_student && !space.can_reserve
              ? "/students/login/"
              : `/parking/reserve/?space=${encodeURIComponent(space.id)}`;
            const note = document.createElement("span");
            note.className = "spot-unavailable";
            note.textContent = !space.school_approved
              ? "School participation is not approved"
              : !space.space_authorized
                ? "Authorized parking schedule pending"
                : "Choose another time to reserve";
            if (!space.school_approved || !space.space_authorized) action.append(note);
            else if (!space.available) action.append(note);
            else {
              link.textContent = space.requires_student && !space.can_reserve
                ? "Verified eligible students only →"
                : "Reserve this space →";
              action.append(link);
            }
          }
        }
        const mapItem = spaceMarkers.get(String(space.id));
        if (mapItem) {
          mapItem.location.available = space.available;
          mapItem.location.can_reserve = space.can_reserve;
          const location = mapItem.location;
          mapItem.detail.textContent =
            `${location.school_name ? `${location.school_name} · ` : ""}` +
            `${location.space_number ? `Space ${location.space_number} · ` : ""}` +
            `$${location.price}/hour · ${space.is_booked ? "Booked" : space.available ? "Available" : "Unavailable"} · ` +
            `${location.is_sample ? "Sample data" : "Location listing"}`;
          if (mapItem.marker.getPopup()) {
            const popup = mapItem.marker.getPopup().getContent();
            const existingLink = popup.querySelector("a");
            if (existingLink) existingLink.remove();
            if (space.available && space.can_reserve) {
              const reserve = document.createElement("a");
              reserve.href = `/parking/reserve/?space=${encodeURIComponent(space.id)}`;
              reserve.textContent = "Reserve this space";
              popup.append(reserve);
            }
          }
        }
      });
      const updated = new Date(payload.updated_at).toLocaleTimeString();
      availabilityStatus.textContent = `Availability updated ${updated}. Refreshes automatically.`;
    } catch (error) {
      availabilityStatus.textContent =
        "Live availability could not be refreshed. Search results may be out of date.";
    }
  };
  if (availabilityStatus) {
    refreshAvailability();
    window.setInterval(refreshAvailability, 30000);
  }

  let installPrompt;
  const installButton = document.getElementById("install-app");
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    if (installButton) installButton.hidden = false;
  });
  if (installButton) {
    installButton.addEventListener("click", async () => {
      if (!installPrompt) return;
      installPrompt.prompt();
      await installPrompt.userChoice;
      installPrompt = null;
      installButton.hidden = true;
    });
  }
})();
