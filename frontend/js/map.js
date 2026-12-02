// Map view of Trip Options (P6A Scenario 6), using OpenStreetMap through Leaflet. Leaflet loads
// only when a map is needed; if it can't load (offline), the list still works on its own.

const LEAFLET_CSS = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css";
const LEAFLET_JS = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js";
let loading;

function loadLeaflet() {
  if (window.L) return Promise.resolve(window.L);
  loading ??= new Promise((resolve, reject) => {
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = LEAFLET_CSS;
    document.head.appendChild(css);
    const script = document.createElement("script");
    script.src = LEAFLET_JS;
    script.onload = () => resolve(window.L);
    script.onerror = reject;
    document.head.appendChild(script);
  });
  return loading;
}

const PIN_COLORS = { Accommodation: "#0e7c86", Activity: "#e0704f", Restaurant: "#c2851a", Transportation: "#3b5ba9" };

/**
 * Draws options that have coordinates. Returns { focus(optionId) } so a list can highlight a pin,
 * or null when nothing could be drawn.
 */
export async function renderOptionsMap(el, options, describe) {
  const placed = options.filter((o) => o.location?.latitude != null && o.location?.longitude != null);
  if (!placed.length) return null;
  let L;
  try {
    L = await loadLeaflet();
  } catch {
    el.innerHTML = `<p class="muted small-text map-fallback">The map couldn't load. Check your internet connection.</p>`;
    return null;
  }
  const map = L.map(el, { scrollWheelZoom: false });
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);

  const markers = new Map();
  for (const o of placed) {
    const color = o.status === "Confirmed" ? "#2f9e6e" : PIN_COLORS[o.option_type] ?? "#0e7c86";
    const marker = L.circleMarker([o.location.latitude, o.location.longitude], {
      radius: 10, color: "#fff", weight: 3, fillColor: color, fillOpacity: 1,
    }).addTo(map).bindPopup(describe(o));
    markers.set(o.option_id, marker);
  }
  const bounds = L.latLngBounds(placed.map((o) => [o.location.latitude, o.location.longitude]));
  map.fitBounds(bounds, { padding: [40, 40], maxZoom: 14 });
  setTimeout(() => map.invalidateSize(), 50);

  return {
    focus(optionId) {
      const marker = markers.get(optionId);
      if (!marker) return;
      map.setView(marker.getLatLng(), Math.max(map.getZoom(), 14));
      marker.openPopup();
    },
  };
}

/**
 * Looks an address up on OpenStreetMap's Nominatim service (only when the person clicks
 * "Find on map"). Returns { latitude, longitude, label } or null.
 */
export async function geocode(address) {
  const url = `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(address)}`;
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  if (!res.ok) return null;
  const [hit] = await res.json();
  return hit ? { latitude: Number(Number(hit.lat).toFixed(6)), longitude: Number(Number(hit.lon).toFixed(6)), label: hit.display_name } : null;
}
