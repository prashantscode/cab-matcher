import { afterEach, describe, expect, it, vi } from "vitest";
import { createBooking, finishBooking, getDrivers, getNearest, sendChat } from "./api";

function mockFetch(response) {
  const fake = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fake);
  return fake;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api", () => {
  it("asks /drivers for a circle, rounding the radius to 2 decimals", async () => {
    const fake = mockFetch({ ok: true, json: async () => ({ count: 0, drivers: [] }) });

    await getDrivers(22.7196, 75.8577, 3.14159, 500);

    const url = new URL(fake.mock.calls[0][0]);
    expect(url.pathname).toBe("/drivers");
    expect(url.searchParams.get("lat")).toBe("22.7196");
    expect(url.searchParams.get("lon")).toBe("75.8577");
    expect(url.searchParams.get("radius_km")).toBe("3.14");
    expect(url.searchParams.get("limit")).toBe("500");
  });

  it("asks /nearest for 3 drivers by default", async () => {
    const fake = mockFetch({ ok: true, json: async () => ({ drivers: [] }) });

    await getNearest(22.7, 75.8);

    const url = new URL(fake.mock.calls[0][0]);
    expect(url.pathname).toBe("/nearest");
    expect(url.searchParams.get("k")).toBe("3");
  });

  it("turns an error status into a readable error", async () => {
    mockFetch({ ok: false, status: 503 });
    await expect(getNearest(1, 2)).rejects.toThrow("/nearest returned 503");
  });

  it("explains a network or CORS failure in plain words", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(getNearest(1, 2)).rejects.toThrow(/Cannot reach the API/);
  });
});

describe("booking and chat calls", () => {
  it("creates a booking with a JSON POST", async () => {
    const fake = mockFetch({ ok: true, json: async () => ({ booking_id: "abc" }) });

    await createBooking(22.75, 75.89);

    const [url, options] = fake.mock.calls[0];
    expect(new URL(url).pathname).toBe("/bookings");
    expect(options.method).toBe("POST");
    expect(options.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(options.body)).toEqual({ lat: 22.75, lon: 75.89 });
  });

  it("keeps the status code on an error so the page can explain it", async () => {
    mockFetch({ ok: false, status: 404 });
    await expect(createBooking(1, 2)).rejects.toMatchObject({ status: 404 });
  });

  it("completes or cancels a booking by id", async () => {
    const fake = mockFetch({ ok: true, json: async () => ({}) });

    await finishBooking("abc123", "complete");
    await finishBooking("abc123", "cancel");

    expect(new URL(fake.mock.calls[0][0]).pathname).toBe("/bookings/abc123/complete");
    expect(new URL(fake.mock.calls[1][0]).pathname).toBe("/bookings/abc123/cancel");
    expect(fake.mock.calls[0][1].method).toBe("POST");
  });

  it("refuses an unknown booking action before sending anything", () => {
    const fake = mockFetch({ ok: true, json: async () => ({}) });
    expect(() => finishBooking("abc123", "delete")).toThrow(/Unknown booking action/);
    expect(fake).not.toHaveBeenCalled();
  });

  it("sends a chat message as JSON", async () => {
    const fake = mockFetch({ ok: true, json: async () => ({ answer: "hi" }) });

    await sendChat("3 nearest cabs to Rajwada");

    const [url, options] = fake.mock.calls[0];
    expect(new URL(url).pathname).toBe("/agent/chat");
    expect(JSON.parse(options.body)).toEqual({ message: "3 nearest cabs to Rajwada" });
  });
});

describe("rate limiting", () => {
  it("shows the server's 429 message so the person knows how long to wait", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: false, status: 429,
      json: async () => ({ detail: "Too many chat requests. Try again in 42 seconds." }),
    }));
    await expect(sendChat("hi")).rejects.toMatchObject({
      status: 429, message: "Too many chat requests. Try again in 42 seconds.",
    });
  });
});

describe("ETA matching", () => {
  it("asks the API for the soonest drivers by default", async () => {
    const fake = mockFetch({ ok: true, json: async () => ({ drivers: [] }) });
    await getNearest(22.7, 75.8);
    expect(new URL(fake.mock.calls[0][0]).searchParams.get("sort")).toBe("eta");
  });

  it("books by ETA with a query parameter and the same JSON body", async () => {
    const fake = mockFetch({ ok: true, json: async () => ({}) });
    await createBooking(22.75, 75.89);
    const [url, options] = fake.mock.calls[0];
    expect(new URL(url).searchParams.get("sort")).toBe("eta");
    expect(JSON.parse(options.body)).toEqual({ lat: 22.75, lon: 75.89 });
  });
});