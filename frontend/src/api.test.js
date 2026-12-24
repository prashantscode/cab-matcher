import { afterEach, describe, expect, it, vi } from "vitest";
import { getDrivers, getNearest } from "./api";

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