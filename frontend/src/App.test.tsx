import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { en } from "./i18n/en";
import { t } from "./i18n/t";
import { fakeClient, jsonResponse, urlOf } from "./test/fakeApi";

const SONG = {
  id: "a",
  title: "Creep",
  artist: "Radiohead",
  duration_sec: 238,
  created_at: "2026-03-05T10:00:00",
  tuning: "standard",
  last_position_sec: 0,
  last_speed: 1,
};

function renderApp(dialogPath: string | null = null) {
  const { client, fetchFn } = fakeClient({
    "GET /api/settings": () => jsonResponse({ latency_offset_ms: 0, default_tuning: "eb" }),
    "GET /api/songs": () => jsonResponse([SONG]),
    "POST /api/dialog/open-audio": () => jsonResponse({ path: dialogPath }),
    "GET /api/diagnostics": () => jsonResponse({ version: "1", os: "x", log_tail: [] }),
  });
  render(<App client={client} />);
  return { fetchFn };
}

describe("App", () => {
  it("renders the transport bar, the tab area, the mixer and the navigation", () => {
    renderApp();

    // getBy* throws when a region is missing, so each call is an assertion.
    screen.getByRole("button", { name: en["transport.play"] });
    screen.getByRole("region", { name: en["tab.label"] });
    screen.getByRole("complementary", { name: en["mixer.title"] });
    screen.getByRole("navigation", { name: en["nav.label"] });
  });

  it("lists the navigation items in order", () => {
    renderApp();

    const nav = screen.getByRole("navigation", { name: en["nav.label"] });
    const labels = within(nav)
      .getAllByRole("button")
      .map((button) => button.textContent);
    expect(labels).toEqual([en["nav.songs"], en["nav.import"], en["nav.settings"], en["nav.help"]]);
  });

  it("keeps Play disabled until a song is open", () => {
    renderApp();

    const play = screen.getByRole("button", { name: en["transport.play"] });
    expect((play as HTMLButtonElement).disabled).toBe(true);
  });

  it("keeps the export button disabled while no score is shown", () => {
    renderApp();

    const exportButton = screen.getByRole("button", { name: en["export.button"] });
    expect((exportButton as HTMLButtonElement).disabled).toBe(true);
  });

  it("moves the pressed state to the clicked speed", () => {
    renderApp();

    const half = screen.getByRole("button", { name: t("transport.speedAria", { value: 0.5 }) });
    const normal = screen.getByRole("button", { name: t("transport.speedAria", { value: 1 }) });
    expect(normal.getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(half);
    expect(half.getAttribute("aria-pressed")).toBe("true");
    expect(normal.getAttribute("aria-pressed")).toBe("false");
  });

  it("shows the tab placeholder text", () => {
    renderApp();

    screen.getByText(en["tab.placeholder"]);
  });

  it("opens My songs in a dialog and closes it with Escape", async () => {
    renderApp();

    fireEvent.click(screen.getByRole("button", { name: en["nav.songs"] }));
    const dialog = screen.getByRole("dialog", { name: en["library.title"] });
    await screen.findByText("Creep");

    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens the settings and the help dialogs from the bottom bar", async () => {
    renderApp();

    fireEvent.click(screen.getByRole("button", { name: en["nav.settings"] }));
    screen.getByRole("dialog", { name: en["settings.title"] });
    fireEvent.click(await screen.findByRole("button", { name: en["common.cancel"] }));

    fireEvent.click(screen.getByRole("button", { name: en["nav.help"] }));
    screen.getByRole("dialog", { name: en["help.title"] });
  });

  it("does nothing when the file dialog is cancelled", async () => {
    const { fetchFn } = renderApp(null);

    fireEvent.click(screen.getByRole("button", { name: en["nav.import"] }));

    await waitFor(() => {
      expect(fetchFn.mock.calls.some(([input]) => urlOf(input) === "/api/dialog/open-audio")).toBe(true);
    });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens the import options for the file the dialog returned", async () => {
    renderApp("C:\\Music\\Creep.mp3");

    fireEvent.click(screen.getByRole("button", { name: en["nav.import"] }));

    const dialog = await screen.findByRole("dialog", { name: en["import.title"] });
    await waitFor(() => {
      expect(within(dialog).getByLabelText<HTMLSelectElement>(en["import.field.tuning"]).value).toBe("eb");
    });
    expect(within(dialog).getByLabelText<HTMLInputElement>(en["import.field.title"]).value).toBe("Creep");
  });
});
