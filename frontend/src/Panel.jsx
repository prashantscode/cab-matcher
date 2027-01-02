// The status panel: numbers, legend, the nearest drivers, and the booking controls.
export default function Panel({
  stats = { count: 0, ms: null },
  nearest = [],
  error = "",
  rider = null,
  booking = null,
  working = false,
  actionError = "",
  onBook = () => {},
  onFinish = () => {},
}) {
  return (
    <div className="panel">
      <strong>cab-matcher</strong>
      <div>Drivers loaded: {stats.count}</div>
      <div>Last API call: {stats.ms ?? "-"} ms</div>

      <div className="legend">
        <span><i className="dot free" /> free</span>
        <span><i className="dot nearest" /> nearest</span>
        <span><i className="dot busy" /> busy</span>
        <span><i className="dot yours" /> yours</span>
      </div>

      {!rider && <small>Click the map to place a rider, or ask the chat.</small>}

      {nearest.length > 0 && (
        <pre className="nearest">
          {nearest.map((d) => `${d.driver_id}  ${d.distance_km} km  ${d.eta_min ?? "-"} min`).join("\n")}
        </pre>
      )}

      {rider && !booking && (
        <button className="btn primary" disabled={working} onClick={onBook}>
          {working ? "Booking..." : "Book nearest driver"}
        </button>
      )}

      {booking && (
        <div className="booking">
          <div>
            <strong>Booked {booking.driver_id}</strong> · {booking.distance_km} km away{booking.eta_min != null && ` · arrives in ~${booking.eta_min} min`}
          </div>
          <small>Booking id: {booking.booking_id}</small>
          <div className="row">
            <button className="btn primary" disabled={working} onClick={() => onFinish("complete")}>
              Complete trip
            </button>
            <button className="btn danger" disabled={working} onClick={() => onFinish("cancel")}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {actionError && <div className="error">{actionError}</div>}
      {error && <div className="error">{error}</div>}
    </div>
  );
}