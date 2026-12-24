import { describe, expect, it, vi } from "vitest";

describe("api error handling", () => {
  it("uses mock API in test mode", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const { api } = await import("../api/client");
    await expect(api.createOrder()).resolves.toHaveProperty("order_id");
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});
