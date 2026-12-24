import L from "leaflet";
import "leaflet/dist/leaflet.css";
import {
  CircleMarker,
  MapContainer,
  Marker,
  Polyline,
  TileLayer,
  Tooltip,
  useMapEvents,
} from "react-leaflet";
import LiveData from "./LiveData";

const CENTER = [22.7196, 75.8577];
const BLUE = "#1f6feb";
const GREEN = "#1a7f37";

// A plain red dot made with CSS (see .rider-pin in App.css), so we need no image files.
const riderIcon = L.divIcon({ className: "rider-pin", iconSize: [22, 22] });

// Draws nothing. Listens for clicks on the map and reports where they happened.
function ClickToPlaceRider({ onPlace }) {
  useMapEvents({
    click: (e) => onPlace({ lat: e.latlng.lat, lng: e.latlng.lng }),
  });
  return null;
}

export default function MapView({
  drivers,
  rider,
  nearestIds,
  onPlaceRider,
  onDrivers,
  onNearest,
  onStats,
  onError,
}) {
  const winners = drivers.filter((d) => nearestIds.has(d.driver_id));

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

      {/* One dot per driver. The key tells React which dot is which, so it moves them. */}
      {drivers.map((d) => {
        const isWinner = nearestIds.has(d.driver_id);
        return (
          <CircleMarker
            key={d.driver_id}
            center={[d.lat, d.lon]}
            radius={isWinner ? 8 : 5}
            pathOptions={{ color: isWinner ? GREEN : BLUE, weight: 1, fillOpacity: 0.8 }}
          >
            <Tooltip>{d.driver_id}</Tooltip>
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