// Everything that talks to the backend lives in this one file.
const API = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

async function getJson(path, params) {
  const url = `${API}${path}?${new URLSearchParams(params)}`;
  let res;
  try {
    res = await fetch(url);
  } catch {
    // fetch only throws when the request never got an answer (server down, or CORS blocked it).
    throw new Error("Cannot reach the API. Is the server running, and does it allow this origin (CORS)?");
  }
  if (!res.ok) {
    throw new Error(`${path} returned ${res.status}`);
  }
  return res.json();
}

// Drivers inside a circle: used to draw the dots.
export function getDrivers(lat, lon, radiusKm, limit = 500) {
  return getJson("/drivers", { lat, lon, radius_km: radiusKm.toFixed(2), limit });
}

// The k nearest drivers to a rider.
export function getNearest(lat, lon, k = 3) {
  return getJson("/nearest", { lat, lon, k });
}