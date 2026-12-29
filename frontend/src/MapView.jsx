import { useEffect } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import {
  CircleMarker,
  MapContainer,
  Marker,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
  useMapEvents,
} from "react-leaflet";
import LiveData from "./LiveData";

const CENTER = [22.7196, 75.8577];
const BLUE = "#1f6feb"; // free driver
const GREEN = "#1a7f37"; // one of the 3 nearest
const GREY = "#8b949e"; // busy (has a booking)
const AMBER = "#d29922"; // the driver you booked

// A plain red dot made with CSS (see .rider-pin in App.css), so we need no image files.
const riderIcon = L.divIcon({ className: "rider-pin", iconSize: [22, 22] });

// Draws nothing. Listens for clicks on the map and reports where they happened.
function ClickToPlaceRider({ onPlace }) {
  useMapEvents({
    click: (e) => onPlace({ lat: e.latlng.lat, lng: e.latlng.lng }),
  });
  return null;
}

// Draws nothing. Glides the map to a spot whenever `focus` changes (used by the chat).
function FlyToFocus({ focus }) {
  const map = useMap();
  useEffect(() => {
    if (focus) {
      map.flyTo([focus.lat, focus.lng], Math.max(map.getZoom(), 14), { duration: 0.8 });
    }
  }, [focus, map]);
  return null;
}

function dotStyle(d, isBooked, isWinner) {
  if (isBooked) return { color: AMBER, radius: 10, weight: 3, fillOpacity: 0.9 };
  if (d.busy) return { color: GREY, radius: 5, weight: 1, fillOpacity: 0.7 };
  if (isWinner) return { color: GREEN, radius: 8, weight: 1, fillOpacity: 0.8 };
  return { color: BLUE, radius: 5, weight: 1, fillOpacity: 0.8 };
}

export default function MapView({
  drivers,
  rider,
  nearestIds,
  bookedId,
  focus,
  onPlaceRider,
  onDrivers,
  onNearest,
  onStats,
  onError,
}) {
  const winners = drivers.filter((d) => nearestIds.has(d.driver_id));
  const booked = drivers.find((d) => d.driver_id === bookedId);

  return (
    <MapContainer center={CENTER} zoom={13} className="map">
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution="&copy; OpenStreetMap contributors"
        maxZoom={19}
      />

      <LiveData
        rider={rider}
        onDrivers={onDrivers}
        onNearest={onNearest}
        onStats={onStats}
        onError={onError}
      />
      <ClickToPlaceRider onPlace={onPlaceRider} />
      <FlyToFocus focus={focus} />

      {/* One dot per driver. The key tells React which dot is which, so it moves them. */}
      {drivers.map((d) => {
        const isBooked = d.driver_id === bookedId;
        const { color, radius, weight, fillOpacity } = dotStyle(d, isBooked, nearestIds.has(d.driver_id));
        return (
          <CircleMarker
            key={d.driver_id}
            center={[d.lat, d.lon]}
            radius={radius}
            pathOptions={{ color, weight, fillOpacity }}
          >
            <Tooltip>
              {d.driver_id}
              {isBooked ? " (your driver)" : d.busy ? " (busy)" : ""}
            </Tooltip>
          </CircleMarker>
        );
      })}

      {rider &&
        winners.map((d) => (
          <Polyline
            key={d.driver_id}
            positions={[
              [rider.lat, rider.lng],
              [d.lat, d.lon],
            ]}
            pathOptions={{ color: GREEN, weight: 2 }}
          />
        ))}

      {/* A dashed amber line from the rider to the driver they booked. */}
      {rider && booked && (
        <Polyline
          positions={[
            [rider.lat, rider.lng],
            [booked.lat, booked.lon],
          ]}
          pathOptions={{ color: AMBER, weight: 3, dashArray: "6 6" }}
        />
      )}

      {rider && (
        <Marker
          position={[rider.lat, rider.lng]}
          icon={riderIcon}
          draggable
          eventHandlers={{
            dragend: (e) => {
              const p = e.target.getLatLng();
              onPlaceRider({ lat: p.lat, lng: p.lng });
            },
          }}
        />
      )}
    </MapContainer>
  );
}
