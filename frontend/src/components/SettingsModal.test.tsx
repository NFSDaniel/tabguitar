import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { en } from "../i18n/en";
import { fakeClient, jsonResponse } from "../test/fakeApi";
import { type ClickContext } from "../settings/metronome";
import { SettingsModal } from "./SettingsModal";

/** A click context that accepts every call and counts the clicks it was asked to schedule. */
function fakeClickContext() {
  const context = {
    currentTime: 0,
    destination: { connect: () => undefined },
    createOscillator: () => ({
      frequency: { value: 0 },
      connect: () => undefined,
      start: vi.fn(),
      stop: vi.fn(),
    }),
    createGain: () => ({
      gain: { setValueAtTime: vi.fn() },
      connect: () => undefined,
    }),
    close: vi.fn(() => Promise.resolve()),
  };
  return { context, create: () => context as unknown as ClickContext };
}

/** The JSON body of a request, or null when it has none. */
function bodyOf(init: RequestInit | undefined): unknown {
  const body = init?.body;
  return typeof body === "string" ? (JSON.parse(body) as unknown) : null;
}

function renderSettings(options: { put?: () => Response; createClickContext?: () => ClickContext } = {}) {
  const { client, fetchFn } = fakeClient({
    "GET /api/settings": () => jsonResponse({ latency_offset_ms: 30, default_tuning: "dropd" }),
    "PUT /api/settings": options.put ?? ((init) => jsonResponse(bodyOf(init))),
  });
  const onSaved = vi.fn();
  const onClose = vi.fn();
  render(
    <SettingsModal
      client={client}
      onSaved={onSaved}
      onClose={onClose}
      createClickContext={options.createClickContext}
    />,
  );
  return { fetchFn, onSaved, onClose };
}

async function loaded() {
  await waitFor(() => {
    expect(screen.getByLabelText<HTMLInputElement>(en["settings.latencyInput"]).value).toBe("30");
  });
}

describe("SettingsModal", () => {
  it("shows the saved latency and tuning", async () => {
    renderSettings();
    await loaded();

    expect(screen.getByLabelText<HTMLSelectElement>(en["settings.tuning"]).value).toBe("dropd");
    expect(screen.getByRole<HTMLInputElement>("slider", { name: en["settings.latency"] }).value).toBe("30");
  });

  it("keeps the slider and the number field in step", async () => {
    renderSettings();
    await loaded();

    fireEvent.change(screen.getByRole("slider", { name: en["settings.latency"] }), { target: { value: "-80" } });
    expect(screen.getByLabelText<HTMLInputElement>(en["settings.latencyInput"]).value).toBe("-80");
  });

  it("saves the clamped latency and the tuning, then reports the saved settings", async () => {
    const { fetchFn, onSaved } = renderSettings();
    await loaded();

    fireEvent.change(screen.getByLabelText(en["settings.latencyInput"]), { target: { value: "400" } });
    fireEvent.click(screen.getByRole("button", { name: en["common.save"] }));

    await waitFor(() => {
      expect(onSaved).toHaveBeenCalledTimes(1);
    });
    const put = fetchFn.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(put?.[1]?.method).toBe("PUT");
    expect(put?.[1]?.body).toBe('{"latency_offset_ms":150,"default_tuning":"dropd"}');
  });

  it("refuses an empty latency without calling the server", async () => {
    const { fetchFn, onSaved } = renderSettings();
    await loaded();

    fireEvent.change(screen.getByLabelText(en["settings.latencyInput"]), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: en["common.save"] }));

    expect(screen.getByRole("alert").textContent).toBe(en["settings.latencyInvalid"]);
    expect(onSaved).not.toHaveBeenCalled();
    expect(fetchFn.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
  });

  it("shows a message when the settings cannot be saved", async () => {
    const { onSaved } = renderSettings({ put: () => jsonResponse({ error: "internal", message: "x" }, 500) });
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: en["common.save"] }));

    expect((await screen.findByRole("alert")).textContent).toBe(en["settings.saveFailed"]);
    expect(onSaved).not.toHaveBeenCalled();
  });

  it("starts and stops the calibration click and closes the audio context on stop", async () => {
    const { context, create } = fakeClickContext();
    renderSettings({ createClickContext: create });
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: en["settings.calibrate"] }));
    expect(screen.getByRole("button", { name: en["settings.calibrateStop"] })).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: en["settings.calibrateStop"] }));
    expect(screen.getByRole("button", { name: en["settings.calibrate"] })).toBeDefined();
    expect(context.close).toHaveBeenCalledTimes(1);
  });

  it("stops the click when the dialog closes", async () => {
    const { context, create } = fakeClickContext();
    const { onClose } = renderSettings({ createClickContext: create });
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: en["settings.calibrate"] }));
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(context.close).toHaveBeenCalledTimes(1);
  });

  it("explains when the audio output cannot be used for the click", async () => {
    renderSettings({
      createClickContext: () => {
        throw new Error("no audio");
      },
    });
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: en["settings.calibrate"] }));
    expect(screen.getByRole("alert").textContent).toBe(en["settings.calibrateUnavailable"]);
  });

  it("closes with Cancel", async () => {
    const { onClose } = renderSettings();
    await loaded();

    fireEvent.click(screen.getByRole("button", { name: en["common.cancel"] }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
