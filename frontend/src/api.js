// Everything that talks to the backend lives in this one file.
const API = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

// One helper for every call. GET by default; pass `body` to send JSON (POST).
async function request(method, path, { params, body } = {}) {
  const query = params ? `?${new URLSearchParams(params)}` : "";
  const options = { method };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(`${API}${path}${query}`, options);
  } catch {
    // fetch only throws when the request never got an answer (server down, or CORS blocked it).
    throw new Error("Cannot reach the API. Is the server running, and does it allow this origin (CORS)?");
  }
  if (!res.ok) {
    let message = `${path} returned ${res.status}`;
    if (res.status === 429) {
      // Rate limited: the server's message says how long to wait ("Try again in 42 seconds.").
      const body = await res.json().catch(() => ({}));
      message = body.detail ?? "Too many requests. Please wait a moment.";
    }
    const err = new Error(message);
    err.status = res.status; // the page uses this to show a friendlier message (404 = nobody free)
    throw err;
  }
  return res.json();
}

// Drivers inside a circle: used to draw the dots. Each one has a busy flag.
export function getDrivers(lat, lon, radiusKm, limit = 500) {
  return request("GET", "/drivers", { params: { lat, lon, radius_km: radiusKm.toFixed(2), limit } });
}

// The k nearest free drivers to a rider.
export function getNearest(lat, lon, k = 3, sort = "eta") {
  return request("GET", "/nearest", { params: { lat, lon, k, sort } });
}

// Book the nearest free driver. The backend picks the driver atomically.
export function createBooking(lat, lon, sort = "eta") {
  return request("POST", "/bookings", { params: { sort }, body: { lat, lon } });
}

// Finish a booking: action is "complete" or "cancel". Either one frees the driver.
export function finishBooking(bookingId, action) {
  if (action !== "complete" && action !== "cancel") {
    throw new Error(`Unknown booking action: ${action}`);
  }
  return request("POST", `/bookings/${bookingId}/${action}`);
}

// Talk to the agent. It can answer questions or PROPOSE a booking (pending_booking),
// but it never books by itself: the page asks the person first.
export function sendChat(message) {
  return request("POST", "/agent/chat", { body: { message } });
}