import { useMemo, useState } from "react";
import "./App.css";
import MapView from "./MapView";
import Panel from "./Panel";

// App owns the data. The map draws it, and the panel shows a summary of it.
export default function App() {
  const [drivers, setDrivers] = useState([]); // every dot on the map
  const [rider, setRider] = useState(null); // {lat, lng} once you click
  const [nearest, setNearest] = useState([]); // the 3 nearest: [{driver_id, distance_km}]
  const [stats, setStats] = useState({ count: 0, ms: null });
  const [error, setError] = useState("");

  const nearestIds = useMemo(() => new Set(nearest.map((d) => d.driver_id)), [nearest]);

  return (
    <>
      <MapView
        drivers={drivers}
        rider={rider}
        nearestIds={nearestIds}
        onPlaceRider={setRider}
        onDrivers={setDrivers}
        onNearest={setNearest}
        onStats={setStats}
        onError={setError}
      />
      <Panel stats={stats} nearest={nearest} error={error} />
    </>
  );
}