import { useMemo, useState } from "react";
import "./App.css";
import { createBooking, finishBooking } from "./api";
import ChatBox from "./ChatBox";
import MapView from "./MapView";
import Panel from "./Panel";

// App owns the data. The map draws it, the panel and the chat show and change it.
export default function App() {
  const [drivers, setDrivers] = useState([]); // every dot on the map
  const [rider, setRider] = useState(null); // {lat, lng} once you click
  const [nearest, setNearest] = useState([]); // the 3 nearest free drivers
  const [stats, setStats] = useState({ count: 0, ms: null });
  const [error, setError] = useState(""); // problems with the once-a-second refresh
  const [booking, setBooking] = useState(null); // the active booking, if any
  const [working, setWorking] = useState(false); // a booking request is in flight
  const [actionError, setActionError] = useState(""); // problems with booking actions
  const [focus, setFocus] = useState(null); // ask the map to glide somewhere

  const nearestIds = useMemo(() => new Set(nearest.map((d) => d.driver_id)), [nearest]);

  // Book the nearest free driver. Used by both the Book button and the chat's Confirm button.
  // Returns {booking} or {error}.
  async function book(lat, lng) {
    setWorking(true);
    setActionError("");
    try {
      const created = await createBooking(lat, lng);
      setBooking(created);
      return { booking: created };
    } catch (err) {
      const message = err.status === 404 ? "No drivers are available right now." : err.message;
      setActionError(message);
      return { error: message };
    } finally {
      setWorking(false);
    }
  }

  async function finish(action) {
    setWorking(true);
    setActionError("");
    try {
      await finishBooking(booking.booking_id, action);
      setBooking(null);
    } catch (err) {
      if (err.status === 409 || err.status === 404) {
        setBooking(null); // it was already finished (or is gone): nothing left to show
        setActionError("That booking was already finished.");
      } else {
        setActionError(err.message);
      }
    } finally {
      setWorking(false);
    }
  }

  // The chat proposed a spot: show the rider pin there and glide the map to it.
  function showSpot(spot) {
    setRider(spot);
    setFocus({ ...spot });
  }

  return (
    <>
      <MapView
        drivers={drivers}
        rider={rider}
        nearestIds={nearestIds}
        bookedId={booking?.driver_id}
        focus={focus}
        onPlaceRider={setRider}
        onDrivers={setDrivers}
        onNearest={setNearest}
        onStats={setStats}
        onError={setError}
      />
      <Panel
        stats={stats}
        nearest={nearest}
        error={error}
        rider={rider}
        booking={booking}
        working={working}
        actionError={actionError}
        onBook={() => book(rider.lat, rider.lng)}
        onFinish={finish}
      />
      <ChatBox booking={booking} onShowSpot={showSpot} onConfirmBooking={book} />
    </>
  );
}
