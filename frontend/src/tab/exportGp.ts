import type { model } from "@coderline/alphatab";
import { type AlphaTabModule, loadAlphaTab } from "./alphaTabLoader";

/**
 * The score as Guitar Pro 7 bytes, written by alphaTab's Gp7Exporter. `load` is injected for tests;
 * the app uses the shared alphaTab loader, which is already loaded when a TAB is shown.
 */
export async function exportScoreBytes(
  score: model.Score,
  load: () => Promise<AlphaTabModule> = loadAlphaTab,
): Promise<Uint8Array<ArrayBuffer>> {
  const alphaTab = await load();
  // A copy backed by a plain ArrayBuffer: fetch accepts that as a request body.
  return new Uint8Array(new alphaTab.exporter.Gp7Exporter().export(score));
}
