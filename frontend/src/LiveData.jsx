import { useEffect, useRef } from "react";
import { useMap } from "react-leaflet";
import { getDrivers, getNearest } from "./api";

const REFRESH_MS = 1000;

// Distance from the map's center to its corner, in km: a circle that covers the whole screen.
function radiusKm(map) {
  const km = map.getCenter().distanceTo(map.getBounds().getNorthEast()) / 1000;
  return Math.min(Math.max(km, 0.1), 50); // the API accepts 0 < radius <= 50
}

// Draws nothing. Its only job is to ask the API for fresh data every second.
export default function LiveData({ rider, onDrivers, onNearest, onStats, onError }) {
  const map = useMap();

  // Keep the newest rider in a ref, so the timer can read it without being restarted.
  const riderRef = useRef(rider);
  useEffect(() => {
    riderRef.current = rider;
  }, [rider]);

  // The once-a-second loop. Runs when the map appears; the cleanup stops it when it goes away.
  useEffect(() => {
    let stopped = false;
    let timer;

    async function tick() {
      try {
        const center = map.getCenter();
        const started = performance.now();
        const data = await getDrivers(center.lat, center.lng, radiusKm(map));
        onDrivers(data.drivers);
        onStats({ count: data.count, ms: Math.round(performance.now() - started) });

        const r = riderRef.current;
        if (r) {
          onNearest((await getNearest(r.lat, r.lng)).drivers);
        }
        onError("");
      } catch (err) {
        onError(err.message);
      }
      if (!stopped) {
        timer = setTimeout(tick, REFRESH_MS); // start the next round only after this one finished
      }
    }

    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [map, onDrivers, onNearest, onStats, onError]);

  // When the rider moves, match right away instead of waiting for the next tick.
  useEffect(() => {
    if (!rider) return;
    getNearest(rider.lat, rider.lng)
      .then((data) => onNearest(data.drivers))
      .catch((err) => onError(err.message));
  }, [rider, onNearest, onError]);

  return null;
}