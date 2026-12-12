import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { en } from "../i18n/en";
import { MixerPanel } from "./MixerPanel";

describe("MixerPanel", () => {
  it("starts expanded with one row per track", () => {
    render(<MixerPanel />);

    const toggle = screen.getByRole("button", { name: en["mixer.collapse"] });
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    screen.getByRole("button", { name: "Mute Guitar" });
    screen.getByRole("button", { name: "Solo Drums" });
    screen.getByRole("slider", { name: "Volume of Click" });
    screen.getByText(en["mixer.track.rest"]);
  });

  it("collapses and expands when the toggle is pressed", () => {
    render(<MixerPanel />);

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

  it("starts the click track muted and toggles mute and solo", () => {
    render(<MixerPanel />);

    const clickMute = screen.getByRole("button", { name: "Mute Click" });
    expect(clickMute.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(clickMute);
    expect(clickMute.getAttribute("aria-pressed")).toBe("false");

    const guitarSolo = screen.getByRole("button", { name: "Solo Guitar" });
    expect(guitarSolo.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(guitarSolo);
    expect(guitarSolo.getAttribute("aria-pressed")).toBe("true");
  });
});
