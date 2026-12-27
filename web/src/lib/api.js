const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");

async function requestJson(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

export function fetchTripForecasts(routeId, dateStr, signal) {
  return requestJson("/trips", {
    method: "POST",
    body: JSON.stringify({ route_id: routeId, date: dateStr || null }),
    signal,
  });
}

export function fetchLocationEta({ routeId, lat, lon, query }) {
  return requestJson("/location-eta", {
    method: "POST",
    body: JSON.stringify({
      route_id: routeId,
      lat: lat ?? null,
      lon: lon ?? null,
      query: query ?? null,
    }),
  });
}

export function submitCommuterReport(payload) {
  return requestJson("/report", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchRecentReports(routeId, limit = 3, signal) {
  return requestJson(`/reports/${encodeURIComponent(routeId)}?limit=${limit}`, {
    signal,
  });
}
