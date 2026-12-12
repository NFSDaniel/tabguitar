import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { en } from "../i18n/en";
import { initialMixerState, type MixerState } from "../mixer/mixerReducer";
import { MixerPanel } from "./MixerPanel";

function renderPanel(tracks: MixerState = initialMixerState()) {
  const onAction = vi.fn();
  render(<MixerPanel tracks={tracks} onAction={onAction} />);
  return onAction;
}

describe("MixerPanel", () => {
  it("starts expanded with one row per track", () => {
    renderPanel();

    const toggle = screen.getByRole("button", { name: en["mixer.collapse"] });
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    screen.getByRole("button", { name: "Mute Guitar" });
    screen.getByRole("button", { name: "Solo Drums" });
    screen.getByRole("slider", { name: "Volume of Click" });
    screen.getByText(en["mixer.track.rest"]);
  });

  it("collapses and expands when the toggle is pressed", () => {
    renderPanel();

    fireEvent.click(screen.getByRole("button", { name: en["mixer.collapse"] }));

    const toggle = screen.getByRole("button", { name: en["mixer.expand"] });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(document.getElementById("mixer-tracks")?.hidden).toBe(true);

    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: en["mixer.collapse"] }).getAttribute("aria-expanded")).toBe(
      "true",
    );
    expect(document.getElementById("mixer-tracks")?.hidden).toBe(false);
  });

  it("shows the state it is given on the mute and solo buttons", () => {
    const tracks = initialMixerState();
    renderPanel({ ...tracks, click: { ...tracks.click, mute: false }, guitar: { ...tracks.guitar, solo: true } });

    expect(screen.getByRole("button", { name: "Mute Click" }).getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByRole("button", { name: "Solo Guitar" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Solo Bass" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("reports mute, solo and volume changes as actions", () => {
    const onAction = renderPanel();

    fireEvent.click(screen.getByRole("button", { name: "Mute Click" }));
    expect(onAction).toHaveBeenLastCalledWith({ type: "toggleMute", track: "click" });

    fireEvent.click(screen.getByRole("button", { name: "Solo Guitar" }));
    expect(onAction).toHaveBeenLastCalledWith({ type: "toggleSolo", track: "guitar" });

    fireEvent.change(screen.getByRole("slider", { name: "Volume of Bass" }), { target: { value: "0.25" } });
    expect(onAction).toHaveBeenLastCalledWith({ type: "setVolume", track: "bass", vol: 0.25 });
  });
});
