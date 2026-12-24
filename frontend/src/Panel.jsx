export default function Panel({ stats, nearest, error }) {
  return (
    <div className="panel">
      <strong>cab-matcher</strong>
      <div>Drivers loaded: {stats.count}</div>
      <div>Last API call: {stats.ms ?? "-"} ms</div>
      <small>Click the map to place a rider. The 3 nearest drivers turn green.</small>

      {nearest.length > 0 && (
        <pre className="nearest">
          {nearest.map((d) => `${d.driver_id}  ${d.distance_km} km`).join("\n")}
        </pre>
      )}

      {error && <div className="error">{error}</div>}
    </div>
  );
}