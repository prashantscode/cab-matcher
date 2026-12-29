import { useEffect, useRef, useState } from "react";
import { sendChat } from "./api";

const EXAMPLES = ["3 nearest cabs to Vijay Nagar", "book a cab from Palasia"];

let nextId = 1;

// A small chat with the agent. The agent can answer, or propose a booking. A proposal
// shows Confirm / Cancel buttons here, and only the Confirm click makes the real booking.
export default function ChatBox({ booking, onShowSpot, onConfirmBooking }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [thinking, setThinking] = useState(false);
  const [modelName, setModelName] = useState("");
  const listRef = useRef(null);

  // Keep the newest message in view.
  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, thinking]);

  function add(message) {
    setMessages((old) => [...old, { id: nextId++, ...message }]);
  }

  function update(id, changes) {
    setMessages((old) => old.map((m) => (m.id === id ? { ...m, ...changes } : m)));
  }

  async function send(message) {
    const clean = message.trim();
    if (!clean || thinking) return;
    setText("");
    add({ role: "you", text: clean });
    setThinking(true);
    try {
      const reply = await sendChat(clean);
      setModelName(reply.model);
      const pending = reply.pending_booking
        ? { lat: reply.pending_booking.lat, lon: reply.pending_booking.lon, state: "open" }
        : null;
      add({ role: "agent", text: reply.answer, pending });
      if (pending) {
        onShowSpot({ lat: pending.lat, lng: pending.lon }); // put the rider pin there and fly to it
      }
    } catch (err) {
      add({ role: "error", text: err.message });
    } finally {
      setThinking(false);
    }
  }

  async function confirm(message) {
    update(message.id, { pending: { ...message.pending, state: "working" } });
    const result = await onConfirmBooking(message.pending.lat, message.pending.lon);
    if (result.booking) {
      update(message.id, { pending: { ...message.pending, state: "booked" } });
      add({
        role: "agent",
        text: `Booked ${result.booking.driver_id}, ${result.booking.distance_km} km away.`,
      });
    } else {
      update(message.id, { pending: { ...message.pending, state: "open" } });
      add({ role: "error", text: result.error });
    }
  }

  function decline(message) {
    update(message.id, { pending: { ...message.pending, state: "declined" } });
    add({ role: "agent", text: "Okay, nothing was booked." });
  }

  return (
    <div className="chat">
      <div className="chat-title">
        Ask the agent <small>{modelName && `model: ${modelName}`}</small>
      </div>

      <div className="chat-list" ref={listRef}>
        {messages.length === 0 && (
          <div className="chat-hint">
            Try:
            {EXAMPLES.map((example) => (
              <button key={example} className="chip" onClick={() => send(example)}>
                {example}
              </button>
            ))}
          </div>
        )}

        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.role}`}>
            {m.text}
            {m.pending?.state === "open" && (
              <div className="row">
                <button className="btn primary" disabled={!!booking} onClick={() => confirm(m)}>
                  Confirm booking
                </button>
                <button className="btn" onClick={() => decline(m)}>
                  No thanks
                </button>
              </div>
            )}
            {m.pending?.state === "open" && booking && (
              <small>Finish your current booking first.</small>
            )}
            {m.pending?.state === "working" && <small>Booking...</small>}
            {m.pending?.state === "booked" && <small>Confirmed.</small>}
            {m.pending?.state === "declined" && <small>Declined.</small>}
          </div>
        ))}

        {thinking && <div className="msg agent">Thinking...</div>}
      </div>

      <form
        className="chat-form"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="e.g. 3 nearest cabs to Rajwada"
          maxLength={500}
          disabled={thinking}
        />
        <button className="btn primary" disabled={thinking || !text.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}
