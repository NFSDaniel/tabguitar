import { describe, expect, it, vi } from "vitest";
import { createAlphaTabLoader, type AlphaTabModule } from "./alphaTabLoader";

// The module object is never inspected here, only identity matters.
const fakeModule = { marker: "alphaTab" } as unknown as AlphaTabModule;

describe("createAlphaTabLoader", () => {
  it("does not cache a rejected import, so a retry loads the module", async () => {
    const importer = vi
      .fn<() => Promise<AlphaTabModule>>()
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce(fakeModule);
    const load = createAlphaTabLoader(importer);

    await expect(load()).rejects.toThrow("network");
    await expect(load()).resolves.toBe(fakeModule);
    expect(importer).toHaveBeenCalledTimes(2);
  });

  it("imports once after a success and reuses the module", async () => {
    const importer = vi.fn<() => Promise<AlphaTabModule>>().mockResolvedValue(fakeModule);
    const load = createAlphaTabLoader(importer);

    const [first, second] = await Promise.all([load(), load()]);
    await expect(load()).resolves.toBe(fakeModule);
    expect(first).toBe(fakeModule);
    expect(second).toBe(fakeModule);
    expect(importer).toHaveBeenCalledTimes(1);
  });
});
