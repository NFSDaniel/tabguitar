import { describe, expect, it } from "vitest";
import { type AlphaTabModule } from "./alphaTabLoader";
import { exportScoreBytes } from "./exportGp";

/** The score is not inspected: the fake exporter only reports which score it was given. */
function fakeModule(): { module: AlphaTabModule; exported: unknown[] } {
  const exported: unknown[] = [];
  class FakeGp7Exporter {
    export(score: unknown): Uint8Array {
      exported.push(score);
      return new Uint8Array([71, 80, 7]);
    }
  }
  const module = { exporter: { Gp7Exporter: FakeGp7Exporter } } as unknown as AlphaTabModule;
  return { module, exported };
}

describe("exportScoreBytes", () => {
  it("writes the score with the Guitar Pro 7 exporter and returns its bytes", async () => {
    const { module, exported } = fakeModule();
    const score = { title: "Song" } as never;

    const bytes = await exportScoreBytes(score, () => Promise.resolve(module));

    expect(exported).toEqual([score]);
    expect(Array.from(bytes)).toEqual([71, 80, 7]);
  });
});
